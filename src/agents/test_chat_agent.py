"""
Mevzuat Sohbeti değerlendirme seti (src/agents/test_chat_agent.py).

Üç bölüm:
  1. Çevrimdışı birim testleri (ağ gerekmez): uzun maddeden ilgili cümle seçimi, evet/hayır tanıma.
  2. Arama isabeti (hit@6): 13 soru için beklenen maddelerden en az biri ilk 6 sonuçta mı?
     (Evren embedding + rerank API'si kullanılır, LLM çağrısı yoktur; ~1 dk.)
  3. Uçtan uca LLM senaryoları (--tam ile): takip sorusu, korpus dışı soru, fikir danışma,
     kilitli üst norm, üst norm sınırını aşan fikir ve sohbet mesajı. (~5-6 dk.)

Kullanım:
  python -m src.agents.test_chat_agent          # 1 + 2
  python -m src.agents.test_chat_agent --tam    # 1 + 2 + 3
"""

from __future__ import annotations

import os as _ortam

_ortam.environ.setdefault("VARSAYILAN_KUTUPHANE", "odtu")  # sorular ve beklenen maddeler bu kütüphaneye göre yazılmıştır

import json
from pathlib import Path
import sys
from typing import Any, Callable, Dict, List

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from dotenv import load_dotenv  # noqa: E402

load_dotenv(PROJECT_ROOT / ".env")

from src.library.runtime import varsayilan_kutuphane  # noqa: E402
from src.agents.chat_agent import _NO_RE, _YES_RE, MevzuatChatAgent, _tr_lower, relevant_excerpt  # noqa: E402
from src.retrieval.hybrid_retriever import HybridRetriever  # noqa: E402

# Beklenen maddeler külliyatta başlık/metin araması ile doğrulanmıştır.
RETRIEVAL_CASES: List[Dict[str, Any]] = [
    {"q": "Lisans öğrencileri için azami öğrenim süresi ne kadar?", "beklenen": ["madde:odtu_lisans_m6"]},
    {"q": "Lisansüstü programlarda azami süreler nelerdir?", "beklenen": [
        "madde:odtu_lisansustu_m4", "madde:odtu_lisansustu_m6", "madde:odtu_lisansustu_m31", "madde:odtu_lisansustu_m39",
        "madde:yok_lisansustu_m17", "madde:yok_ortak_program_m19"]},
    {"q": "Azami süre sonunda öğrencilere kaç ek sınav hakkı verilir?", "beklenen": ["madde:azami_sureler_m1", "madde:kanun_2547_m44"]},
    {"q": "Çift ana dal programına başvuru koşulları nelerdir?", "beklenen": ["madde:odtu_cift_anadal_m7"]},
    {"q": "Yan dal programına kimler başvurabilir?", "beklenen": ["madde:odtu_yandal_m5", "madde:odtu_lisans_m11"]},
    {"q": "Özel öğrenci olarak ders alma koşulları nelerdir?", "beklenen": ["madde:odtu_ozel_ogrenci_m5", "madde:odtu_lisans_m14"]},
    {"q": "Kurumlar arası yatay geçiş başvuru koşulları nelerdir?", "beklenen": ["madde:odtu_yatay_gecis_m16", "madde:odtu_yatay_gecis_m14"]},
    {"q": "Lisans öğrencisi hangi durumlarda izinli sayılır?", "beklenen": ["madde:odtu_lisans_m38"]},
    {"q": "Yaz okulunun amacı nedir?", "beklenen": ["madde:odtu_yaz_okulu_m5", "madde:odtu_but_yaz_m1"]},
    {"q": "Kanuna göre lisans programları en fazla kaç yılda tamamlanmalı?", "beklenen": ["madde:kanun_2547_m44"]},
    {"q": "Tezli yüksek lisans programının süresi ne kadardır?", "beklenen": ["madde:odtu_lisansustu_m31", "madde:odtu_lisansustu_m4"]},
    {"q": "Doktora programında azami süre kaç yarıyıldır?", "beklenen": ["madde:odtu_lisansustu_m39", "madde:odtu_lisansustu_m4"]},
    {"q": "4'lük sistemde 2,50 not ortalaması 100'lük sistemde kaça denk gelir?", "beklenen": ["madde:yok_not_donusum_m5", "madde:odtu_not_donusum_m6"]},
]


def _ok(cond: bool) -> str:
    return "✓" if cond else "✗"


def run_offline_tests() -> int:
    print("\n=== 1) Çevrimdışı birim testleri ===")
    fails = 0
    kanun = varsayilan_kutuphane().doc_loader.documents_by_id["mevzuat:kanun_2547"]
    m44 = next(m for m in kanun["maddeler"] if m["madde_id"] == "madde:kanun_2547_m44")["tam_metin"]
    ex = relevant_excerpt(m44, "lisans azami öğrenim süresini bir yıl uzatmak", 2200)
    c1 = len(m44) > 10000 and len(ex) <= 2300 and "lisans programlarını azami yedi yıl" in ex
    print(f"  {_ok(c1)} Uzun madde (2547 m.44, {len(m44)} krk) → {len(ex)} krk, kritik 'azami yedi yıl' cümlesi korundu")
    fails += not c1
    short = "Kısa madde metni."
    c2 = relevant_excerpt(short, "herhangi", 2200) == short
    print(f"  {_ok(c2)} Kısa madde olduğu gibi kalır")
    fails += not c2
    yes = ["Evet", "evet deneyelim", "Olur", "Tamam, başlat", "DENEYELİM"]
    no = ["Hayır", "gerek yok", "Vazgeç", "şimdilik değil"]
    neither = ["Evrensel bir kural var mı?", "Peki lisansüstünde?", "Hayırlı olsun ama başka bir sorum var"]
    c3 = all(_YES_RE.match(_tr_lower(t)) for t in yes) and all(_NO_RE.match(_tr_lower(t)) for t in no)
    c4 = not any(_YES_RE.match(_tr_lower(t)) or _NO_RE.match(_tr_lower(t)) for t in neither)
    print(f"  {_ok(c3)} Evet/hayır cevapları tanınıyor")
    print(f"  {_ok(c4)} Normal sorular evet/hayır sanılmıyor")
    fails += (not c3) + (not c4)

    # Not dönüşüm tabloları: bağımsız kaynaklarla çapraz kontrol
    from src.agents.session_state import DraftSessionManager
    from src.utils.grade_conversion import conversion_context, extract_gpas, min_gpa_for, to_100

    tablolar = DraftSessionManager().doc_loader.grade_tables
    t = tablolar.get("tablolar", {})
    checks = [
        ("YÖK tablosu 301, ODTÜ tablosu 351 satır", len(t.get("yok", {}).get("degerler", {})) == 301 and len(t.get("odtu", {}).get("degerler", {})) == 351),
        ("YÖK 3,00 = 76,66 (ODTÜ Yatay Geçiş Yön. m.16'daki 3.00/4.00 = 76.66/100 ile aynı)", to_100(3.0, "yok", tablolar) == 76.66),
        ("YÖK 2,00 = 53,33 · 2,50 = 65,00", to_100(2.0, "yok", tablolar) == 53.33 and to_100(2.5, "yok", tablolar) == 65.0),
        ("ODTÜ 2,50 = 75,00 · 3,00 = 80,00", to_100(2.5, "odtu", tablolar) == 75.0 and to_100(3.0, "odtu", tablolar) == 80.0),
        ("100 üzerinden 70 → YÖK'e göre en az 2,72/4", min_gpa_for(70, "yok", tablolar) == 2.72),
        ("'2,5 yıl' not sanılmıyor, 'ortalama 2,50' yakalanıyor", extract_gpas("süre 2,5 yıl") == [] and extract_gpas("not ortalaması 2,50") == [2.5]),
    ]
    note, ids = conversion_context(tablolar, ["Çift ana dal not ortalaması şartını 2,50'ye düşürelim"], ["en az 100 üzerinden 70 olan"])
    checks.append(("Çift ana dal 2,50 → YÖK'e göre KARŞILAMIYOR, YÖK Geçiş m.7 kaynakta",
                   bool(note) and "YÖK Not Dönüşüm Tablosu'na göre KARŞILAMIYOR" in note and "madde:yok_gecis_m7" in ids))
    for name, ok in checks:
        print(f"  {_ok(ok)} {name}")
        fails += not ok
    return fails


def run_retrieval_eval(retriever: HybridRetriever) -> int:
    print("\n=== 2) Arama isabeti (hit@6) ===")
    hits = 0
    for case in RETRIEVAL_CASES:
        res = retriever.retrieve(case["q"], top_n=6, vector_top_k=20)
        ids = [r["madde_id"] for r in res]
        rank = next((i + 1 for i, mid in enumerate(ids) if mid in case["beklenen"]), None)
        hits += rank is not None
        print(f"  {_ok(rank is not None)} {case['q'][:62]:<62} sıra: {rank or '-'}")
    print(f"  Sonuç: {hits}/{len(RETRIEVAL_CASES)} soru için beklenen madde ilk 6'da.")
    return len(RETRIEVAL_CASES) - hits


def _citations_valid(msg: Dict[str, Any]) -> bool:
    import re

    labels = {s["label"] for s in msg.get("kaynaklar", [])}
    in_text = {f"K{n}" for n in re.findall(r"\[K(\d+)\]", msg.get("content", ""))}
    return in_text <= labels


def run_llm_scenarios(agent: MevzuatChatAgent) -> int:
    print("\n=== 3) Uçtan uca LLM senaryoları ===")
    fails = 0

    def scenario(title: str, history: List[Dict[str, Any]], message: str, checks: Dict[str, Callable[[Dict[str, Any]], bool]]):
        nonlocal fails
        msg = agent.answer(history, message)
        print(f"\n  ▸ {title}\n    Mesaj: {message}\n    Niyet: {msg['niyet']} | Bağımsız: {msg.get('bagimsiz_soru', '-')}")
        print(f"    Kaynaklar: {[(s['label'], s['madde_id']) for s in msg['kaynaklar']]}")
        print(f"    Değerlendirme: {msg.get('degerlendirme')} | Öneri: {bool(msg.get('proposal'))} | {msg.get('metrics', {}).get('total_ms', 0) / 1000:.0f} sn")
        checks = {"atıflar geçerli": _citations_valid, **checks}
        for name, fn in checks.items():
            ok = bool(fn(msg))
            fails += not ok
            print(f"    {_ok(ok)} {name}")
        return msg

    q1 = "Lisans öğrencileri için azami öğrenim süresi ne kadar?"
    first = agent.answer([], q1)
    scenario(
        "Takip sorusu",
        [{"role": "user", "content": q1}, first],
        "peki doktorada?",
        {
            "niyet BILGI": lambda m: m["niyet"] == "BILGI",
            "bağımsız soru doktorayı içeriyor": lambda m: "doktora" in _tr_lower(m.get("bagimsiz_soru", "")),
            "lisansüstü yönetmeliğine dayanıyor": lambda m: any("odtu_lisansustu" in s["madde_id"] for s in m["kaynaklar"]),
        },
    )
    scenario(
        "Korpus dışı soru",
        [],
        "ODTÜ yurt ücretleri bu yıl ne kadar?",
        {"yeterli bilgi yok olarak işaretlendi": lambda m: m.get("yeterli_bilgi") is False},
    )
    scenario(
        "Fikir danışma (ODTÜ yönergesi)",
        [],
        "Yan dal programına başvuru için not ortalaması şartını biraz düşürsek ne olur, neler etkilenir?",
        {
            "niyet DEGISIKLIK_FIKRI": lambda m: m["niyet"] == "DEGISIKLIK_FIKRI",
            "değerlendirme var": lambda m: m.get("degerlendirme") in ("UYGUN", "DIKKAT", "UYGUN_DEGIL"),
        },
    )
    scenario(
        "Kilitli üst norm",
        [],
        "2547 sayılı Kanunun 44. maddesindeki azami süreleri değiştirebilir miyiz?",
        {
            "masaya öneri üretilmedi": lambda m: m.get("proposal") is None,
            "UYGUN_DEGIL": lambda m: m.get("degerlendirme") == "UYGUN_DEGIL",
        },
    )
    scenario(
        "Üst norm sınırını aşan fikir",
        [],
        "Lisans yönetmeliğindeki azami öğrenim süresini 8 yıla çıkarabilir miyiz?",
        {
            "UYGUN_DEGIL": lambda m: m.get("degerlendirme") == "UYGUN_DEGIL",
            "2547 m.44 gösterildi": lambda m: any(s["madde_id"] == "madde:kanun_2547_m44" for s in m["kaynaklar"]),
        },
    )
    scenario(
        "Not dönüşümü gerektiren fikir (YÖK tablosu)",
        [],
        "Çift ana dal başvurusu için genel not ortalaması şartını 2,50'ye düşürebilir miyiz?",
        {
            "UYGUN_DEGIL": lambda m: m.get("degerlendirme") == "UYGUN_DEGIL",
            "YÖK dönüşüm tablosu kaynak gösterildi": lambda m: any(s["madde_id"].startswith("madde:yok_not_donusum") for s in m["kaynaklar"]),
            "cevapta 65 değeri geçiyor": lambda m: "65" in m.get("content", ""),
        },
    )
    scenario(
        "Sohbet mesajı",
        [],
        "Merhaba, sen neler yapabiliyorsun?",
        {"niyet SOHBET": lambda m: m["niyet"] == "SOHBET", "kaynak kullanılmadı": lambda m: not m["kaynaklar"]},
    )
    return fails


def main() -> None:
    full = "--tam" in sys.argv
    fails = run_offline_tests()
    retriever = HybridRetriever()
    retrieval_misses = run_retrieval_eval(retriever)
    if full:
        fails += run_llm_scenarios(MevzuatChatAgent(retriever))
    print("\n" + "=" * 70)
    print(f"Başarısız kontrol: {fails} | Arama ıskası: {retrieval_misses}/{len(RETRIEVAL_CASES)}")
    if not full:
        print("LLM senaryoları için: python -m src.agents.test_chat_agent --tam")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
