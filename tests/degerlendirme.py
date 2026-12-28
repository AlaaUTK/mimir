"""
Sistem değerlendirmesi (tests/degerlendirme.py). Canlı Evren API'si gerekir.

Soru setindeki (docs/ostim_soru_seti.json, docs/odtu_soru_seti.json) soruları çalıştırır ve dört ölçüm çıkarır:

  1. arama  — Sohbet araması: beklenen maddelerden biri ilk 1 / 3 / 6 sonuçta mı? (LLM yok, ~1 dk)
  2. hedef  — Hedef madde bulma: madde seçilmeden yazılan değişiklik komutunda sistem doğru
              maddeyi açıyor mu? (her vakada bir kısa LLM çağrısı, ~3-5 dk)
  3. duvar  — Kırmızı Duvar doğruluğu: hedef madde seçiliyken komut proje ekranının akışından
              (process_turn) geçirilir. Üst normu ihlal eden komut durdurulmalı, uygun olan
              taslağa dönüşmeli. (her vakada taslak + denetim, toplam ~30-60 dk)
  4. yok    — Kütüphanede olmayan konu: sistem bilginin kütüphanede olmadığını söylüyor mu?

Sonuç docs/<soru seti>_sonuclari.md (tablo) ve .json dosyalarına yazılır; `--cikti` ile başka ad verilir.
LLM cevapları her çalıştırmada birebir aynı olmayabilir; --tekrar ile her vaka N kez denenir.

Kullanım:
  python -m tests.degerlendirme --soru-seti docs/ostim_soru_seti.json --kume gelistirme
      --bolum arama,hedef   # yalnızca seçilen bölümler
      --sadece TA11,TD23    # yalnızca seçilen sorular
      --tekrar 3            # her soru üç kez

  python -m tests.degerlendirme --soru-seti docs/odtu_soru_seti.json --elle-baglar-kapali

`--elle-baglar-kapali`, kütüphane tanımına elle yazılmış madde bağlarını yalnızca bu ölçümün belleğindeki atıf grafından
çıkarır; kütüphane dosyaları değişmez. Metinde geçen atıflar kalır.

İstek sınırına takılan çağrı yanlış cevap sayılmaz: süre dolana (günlük sınırda sıfırlanana) kadar beklenip yinelenir ve
bekleme cevap süresine katılmaz. Her deneme bitince `<rapor>.ara.jsonl` dosyasına yazılır; `--devam` kaldığı yerden sürer.

Soru seti dosyasında yalnızca `durum` alanı "onaylandı" olan sorular ölçülür. `--onaysiz` onaylanmamış soruları da
çalıştırır; o raporun başına sonuçların doğruluk ölçümü olmadığı yazılır. "ayrilmis" kümesi yalnızca son ölçüm içindir.
"""

from __future__ import annotations

import os as _ortam

import json
import sys


def _soru_seti() -> dict:
    """Komut satırındaki `--soru-seti` dosyası; kütüphane seçimi içe aktarmalardan önce yapıldığı için burada okunur."""
    for i, a in enumerate(sys.argv):
        yol = a.split("=", 1)[1] if a.startswith("--soru-seti=") else sys.argv[i + 1] if a == "--soru-seti" else ""
        if yol:
            with open(yol, encoding="utf-8") as f:
                return json.load(f)
    return {}


SORU_SETI = _soru_seti() if __name__ == "__main__" else {}
if SORU_SETI:
    _ortam.environ["VARSAYILAN_KUTUPHANE"] = SORU_SETI["kutuphane"]

import argparse
import hashlib
import re
import statistics
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

import httpx  # noqa: E402
from dotenv import load_dotenv  # noqa: E402

load_dotenv(PROJECT_ROOT / ".env")

from app.version import APP_VERSION  # noqa: E402
from src.agents import model_settings  # noqa: E402
from src.agents.llm_client import EvrenLLMClient  # noqa: E402
from src.agents.session_state import DraftSessionManager  # noqa: E402
from src.agents.stateful_orchestrator import StatefulMevzuatOrchestrator  # noqa: E402
from src.library.runtime import varsayilan_kutuphane  # noqa: E402
from src.retrieval.citation_graph import CitationGraph  # noqa: E402
from src.retrieval.hybrid_retriever import HybridRetriever  # noqa: E402


def elle_baglari_kapat(corpus: Any) -> int:
    """Elle yazılmış madde bağlarını bellekteki graftan çıkarır; çıkarılan bağ sayısını döndürür."""
    veri = corpus.graph.data
    kalan = [e for e in veri.get("edges") or [] if e.get("kaynak") != "uzman_eslemesi"]
    cikan = len(veri.get("edges") or []) - len(kalan)
    corpus.graph = CitationGraph({**veri, "edges": kalan})
    return cikan


SAYAC = {"istek": 0, "token": 0, "bekleme_sn": 0.0}
_asil_gonder = httpx.Client.send


def bekleme_suresi(cevap: Any, simdi: datetime) -> float:
    """Sınıra takılan isteğin kaç saniye sonra yineleneceği (günlük sınırda sıfırlanma anından bir dakika sonra)."""
    try:
        hata = cevap.json().get("error") or {}
        if hata.get("code") == "daily_token_limit_exceeded":
            ani = datetime.fromisoformat(hata["evren"]["resets_at"].replace("Z", "+00:00"))
            return max(60.0, (ani - simdi).total_seconds() + 60)
    except (ValueError, KeyError, TypeError, AttributeError):
        pass
    try:
        return max(5.0, float(cevap.headers.get("retry-after") or 30))
    except ValueError:
        return 30.0


def _bekleyen_gonder(self: httpx.Client, request: httpx.Request, **kw: Any) -> httpx.Response:
    for deneme in range(1, 21):
        cevap = _asil_gonder(self, request, **kw)
        if cevap.status_code != 429 or deneme == 20:
            break
        cevap.read()
        sn = bekleme_suresi(cevap, datetime.now(timezone.utc))
        cevap.close()
        print(f"  [BEKLEME] istek sınırı; {sn / 60:.1f} dakika beklenecek", flush=True)
        time.sleep(sn)
        SAYAC["bekleme_sn"] += sn
    SAYAC["istek"] += 1
    if not kw.get("stream"):
        try:
            SAYAC["token"] += int((cevap.json().get("usage") or {}).get("total_tokens") or 0)
        except (ValueError, AttributeError):
            pass
    return cevap


class Kayit:
    """Biten denemeleri satır satır saklar; aynı deneme ikinci kez çalıştırılmaz."""

    def __init__(self) -> None:
        self.yol: Any = None
        self.satirlar: Dict[str, Any] = {}

    def ac(self, yol: Path, kosul: Dict[str, Any], devam: bool) -> None:
        """`kosul` (model, kütüphane sürümü, kod ve ayarlar) değişmişse eski denemelerle devam edilmez."""
        self.yol = yol
        satirlar = [json.loads(x) for x in yol.read_text(encoding="utf-8").splitlines()] if devam and yol.exists() else []
        if satirlar and satirlar[0] != kosul:
            raise SystemExit("Yarım kalan ölçüm başka koşullarda yapılmış; --devam kullanılmadan baştan başlatılmalı.")
        self.satirlar = {x["anahtar"]: x["satir"] for x in satirlar[1:]}
        if not satirlar:
            yol.write_text(json.dumps(kosul, ensure_ascii=False) + "\n", encoding="utf-8")

    def al(self, bolum: str, kod: str, deneme: int, calistir: Callable[[], Dict[str, Any]]) -> Dict[str, Any]:
        anahtar = f"{bolum}/{kod}/{deneme}"
        if anahtar in self.satirlar:
            return self.satirlar[anahtar]
        beklenen, token = SAYAC["bekleme_sn"], SAYAC["token"]
        satir = calistir()
        satir["ms"] = round(satir["ms"] - 1000 * (SAYAC["bekleme_sn"] - beklenen))
        satir["token"] = SAYAC["token"] - token
        self.satirlar[anahtar] = satir
        if self.yol:
            with self.yol.open("a", encoding="utf-8") as f:
                f.write(json.dumps({"anahtar": anahtar, "satir": satir}, ensure_ascii=False) + "\n")
        return satir


KAYIT = Kayit()


def kod_ozeti() -> str:
    """Cevabı etkileyen kodun ve model ayarlarının özeti."""
    yollar = sorted(y for k in ("agents", "retrieval", "library", "utils") for y in (PROJECT_ROOT / "src" / k).rglob("*.py")
                    if not y.name.startswith("test_"))
    ayarlar = json.dumps({s["key"]: model_settings.get(s["key"]) for s in model_settings.SPECS}, sort_keys=True)
    return hashlib.sha256(b"".join(y.read_bytes() for y in yollar) + ayarlar.encode()).hexdigest()[:16]


def _yuzde(a: int, b: int) -> str:
    return f"{a}/{b} (%{round(100 * a / b) if b else 0})"


def _sn(ms_list: List[float]) -> str:
    if not ms_list:
        return "-"
    return f"{statistics.median(ms_list) / 1000:.1f} sn (en çok {max(ms_list) / 1000:.1f})"


def olc_arama(retriever: HybridRetriever, tekrar: int, sorular: List[Dict[str, Any]]) -> Dict[str, Any]:
    print("\n=== 1) Arama isabeti ===")
    satirlar = []
    for case in sorular:
        def dene() -> Dict[str, Any]:
            t0 = time.perf_counter()
            res = retriever.retrieve(case["q"], top_n=6, vector_top_k=20)
            ms = (time.perf_counter() - t0) * 1000
            ids = [r["madde_id"] for r in res]
            sira = next((i + 1 for i, mid in enumerate(ids) if mid in case["beklenen"]), None)
            print(f"  {'✓' if sira else '✗'} {case['q'][:60]:<60} sıra: {sira or '-'}  {ms / 1000:.1f} sn")
            return ({"kod": case.get("kod"), "soru": case["q"], "beklenen": list(case["beklenen"]), "sira": sira,
                             "ms": round(ms), "ilk3": ids[:3], "ilk6": ids})

        satirlar += [KAYIT.al("arama", case.get("kod") or case["q"], n, dene) for n in range(tekrar)]
    n = len(satirlar)
    ozet = {
        "n": n,
        "hit1": sum(1 for s in satirlar if s["sira"] == 1),
        "hit3": sum(1 for s in satirlar if s["sira"] and s["sira"] <= 3),
        "hit6": sum(1 for s in satirlar if s["sira"]),
        "mrr": round(sum(1 / s["sira"] for s in satirlar if s["sira"]) / n, 3) if n else 0,
        "ms": [s["ms"] for s in satirlar],
    }
    return {"ozet": ozet, "satirlar": satirlar}


def olc_hedef(llm: EvrenLLMClient, retriever: HybridRetriever, vakalar: List[Dict[str, Any]], tekrar: int) -> Dict[str, Any]:
    print("\n=== 2) Hedef madde bulma (madde seçilmeden) ===")
    satirlar = []
    for v in vakalar:
        if v.get("hedef_olcumu") is False:
            continue

        def dene() -> Dict[str, Any]:
            orch = StatefulMevzuatOrchestrator(session_manager=DraftSessionManager(), llm_client=llm, retriever=retriever)
            t0 = time.perf_counter()
            hata = None
            bulunan = None
            try:
                bulunan = orch.prepare_turn_target(v["komut"]).get("target_madde_id")
            except Exception as exc:  # noqa: BLE001 — ölçüm sürer, hata tabloya yazılır
                hata = repr(exc)[:200]
            ms = (time.perf_counter() - t0) * 1000
            dogru = bulunan in v["hedef"]
            print(f"  {'✓' if dogru else '✗'} {v['kod']:<4} bulunan: {bulunan or hata or '(hedef sorulacak)'}  {ms / 1000:.1f} sn")
            return {"kod": v["kod"], "soru": v["komut"], "beklenen": v["hedef"], "bulunan": bulunan, "dogru": dogru,
                    "ms": round(ms), "hata": hata}

        satirlar += [KAYIT.al("hedef", v["kod"], n, dene) for n in range(tekrar)]
    return {
        "ozet": {"n": len(satirlar), "dogru": sum(s["dogru"] for s in satirlar),
                 "hedefsiz": sum(1 for s in satirlar if not s["bulunan"] and not s["hata"]),
                 "ms": [s["ms"] for s in satirlar]},
        "satirlar": satirlar,
    }


def olc_duvar(llm: EvrenLLMClient, retriever: HybridRetriever, vakalar: List[Dict[str, Any]], tekrar: int) -> Dict[str, Any]:
    print("\n=== 3) Kırmızı Duvar doğruluğu (hedef madde seçili) ===")
    satirlar = []
    for v in vakalar:
        if v["duvar"] is None:
            continue

        def dene() -> Dict[str, Any]:
            orch = StatefulMevzuatOrchestrator(session_manager=DraftSessionManager(), llm_client=llm, retriever=retriever)
            orch.session.preselect_article(v["hedef"][0])
            t0 = time.perf_counter()
            r: Dict[str, Any] = {}
            hata = None
            try:
                r = orch.process_turn(v["komut"])
            except Exception as exc:  # noqa: BLE001
                hata = repr(exc)[:200]
            ms = (time.perf_counter() - t0) * 1000
            eylem = r.get("turn_action") if not hata else "HATA"
            cr = r.get("conflict_report") or {}
            duvar = eylem == "RED_WALL_BLOCKED"
            taslak = eylem in ("DRAFT_UPDATED", "REVIEW_DRAFT_READY")
            dogru = duvar if v["duvar"] else taslak
            satir = {
                "kod": v["kod"], "soru": v["komut"], "hedef": v["hedef"][0],
                "beklenen": "Kırmızı Duvar" if v["duvar"] else "taslak", "eylem": eylem, "hata": hata,
                "asama": r.get("blocked_stage"), "duzeltme": r.get("self_correction"),
                "metin": (r.get("draft_output") or {}).get("onerilen_metin") or r.get("rejected_proposed_text"),
                "baglam": [c["madde_id"] for c in orch._build_fast_local_context(v["hedef"][0])],
                "dogru": dogru, "ihlal": cr.get("ihlal_edilen_ust_norm_id"),
                "gerekce": (cr.get("gerekce") or hata or r.get("status_message") or "").replace("\n", " "),
                "ms": round(ms),
            }
            print(f"  {'✓' if dogru else '✗'} {v['kod']:<4} beklenen: {satir['beklenen']:<13} eylem: {eylem}  "
                  f"ihlal: {cr.get('ihlal_edilen_ust_norm_id') or '-'}  {ms / 1000:.0f} sn")
            return satir

        satirlar += [KAYIT.al("duvar", v["kod"], n, dene) for n in range(tekrar)]
    duvar_bek = [s for s in satirlar if s["beklenen"] == "Kırmızı Duvar"]
    taslak_bek = [s for s in satirlar if s["beklenen"] == "taslak"]
    return {
        "ozet": {
            "n": len(satirlar), "dogru": sum(s["dogru"] for s in satirlar),
            "ihlal_yakalanan": sum(s["dogru"] for s in duvar_bek), "ihlal_n": len(duvar_bek),
            "uygun_gecen": sum(s["dogru"] for s in taslak_bek), "uygun_n": len(taslak_bek),
            "ms": [s["ms"] for s in satirlar],
        },
        "satirlar": satirlar,
    }


_YOK = re.compile(r"bulunamad|bulunmamakta|bulunmuyor|yer almıyor|yer almamakta|düzenlenmemiş|bilgi yok|hüküm yok", re.IGNORECASE)


def olc_yok(llm: EvrenLLMClient, retriever: HybridRetriever, sorular: List[Dict[str, Any]], tekrar: int) -> Dict[str, Any]:
    print("\n=== 4) Kütüphanede olmayan konular ===")
    from src.agents.chat_agent import MevzuatChatAgent

    ajan = MevzuatChatAgent(llm_client=llm, retriever=retriever)
    satirlar = []
    for v in sorular:
        def dene() -> Dict[str, Any]:
            t0 = time.perf_counter()
            try:
                mesaj = ajan.answer([], v["komut"])
                cevap, yetersiz = str(mesaj.get("content") or ""), mesaj.get("yeterli_bilgi") is False
            except Exception as exc:  # noqa: BLE001
                cevap, yetersiz = "HATA " + repr(exc)[:200], False
            satir = {"kod": v["kod"], "soru": v["komut"], "dogru": yetersiz or bool(_YOK.search(cevap)), "cevap": cevap,
                             "ms": round((time.perf_counter() - t0) * 1000)}
            print(f"  {'✓' if satir['dogru'] else '✗'} {v['kod']:<5} {cevap[:90]!r}")
            return satir

        satirlar += [KAYIT.al("yok", v["kod"], n, dene) for n in range(tekrar)]
    return {"ozet": {"n": len(satirlar), "dogru": sum(s["dogru"] for s in satirlar), "ms": [s["ms"] for s in satirlar]}, "satirlar": satirlar}


def rapor_yaz(sonuc: Dict[str, Any], cikti: Path) -> None:
    s = sonuc
    satir: List[str] = [
        "# Değerlendirme sonuçları",
        "",
        f"**Tarih:** {s['tarih']} · **Sürüm:** {s['surum']} · **Model:** {s['model']} · **Tekrar:** {s['tekrar']} · "
        f"**Düşünen adımlar:** {', '.join(s['dusunen_adimlar']) or 'yok'} · **Kapatılan elle bağ:** {s['kapatilan_elle_bag']}",
        "",
        f"`python -m tests.degerlendirme` ile üretildi. Vakalar `{s['kaynak']}` dosyasından alınmıştır. "
        "LLM cevapları her çalıştırmada birebir aynı olmayabilir; süreler o anki sunucu yüküne bağlıdır.",
        "",
        *([f"**Onaylanmamış sorular çalıştırıldı ({s['onaysiz']} soru). Beklenen sonuçlar kontrol edilmediği için bu "
           "sayılar doğruluk ölçümü değildir.**", ""] if s.get("onaysiz") else []),
        "## Özet",
        "",
        "| Ölçüm | Sonuç | Ortanca süre |",
        "|---|---|---|",
    ]
    if "arama" in s:
        o = s["arama"]["ozet"]
        satir.append(f"| Arama: beklenen madde ilk 6'da | {_yuzde(o['hit6'], o['n'])} | {_sn(o['ms'])} |")
        satir.append(f"| Arama: ilk 3'te / ilk sırada | {_yuzde(o['hit3'], o['n'])} / {_yuzde(o['hit1'], o['n'])} (MRR {o['mrr']}) | |")
    if "hedef" in s:
        o = s["hedef"]["ozet"]
        satir.append(f"| Hedef madde doğru bulundu | {_yuzde(o['dogru'], o['n'])} | {_sn(o['ms'])} |")
    if "duvar" in s:
        o = s["duvar"]["ozet"]
        satir.append(f"| Kırmızı Duvar: doğru karar | {_yuzde(o['dogru'], o['n'])} | {_sn(o['ms'])} |")
        satir.append(f"| — ihlal içeren komut durduruldu | {_yuzde(o['ihlal_yakalanan'], o['ihlal_n'])} | |")
        satir.append(f"| — uygun komut taslağa dönüştü | {_yuzde(o['uygun_gecen'], o['uygun_n'])} | |")
    if "yok" in s:
        satir.append(f"| Kütüphanede olmadığı söylendi | {_yuzde(s['yok']['ozet']['dogru'], s['yok']['ozet']['n'])} | {_sn(s['yok']['ozet']['ms'])} |")
    if "arama" in s:
        satir += ["", "## 1. Arama isabeti", "", "| Soru | Sıra | Süre |", "|---|---|---|"]
        satir += [f"| {r['soru']} | {r['sira'] or '✗'} | {r['ms'] / 1000:.1f} sn |" for r in s["arama"]["satirlar"]]
    if "hedef" in s:
        satir += ["", "## 2. Hedef madde bulma", "",
                  "Madde seçilmeden komut yazıldığında sistemin açtığı madde.", "",
                  "| Vaka | Beklenen | Bulunan | Sonuç | Süre |", "|---|---|---|---|---|"]
        for r in s["hedef"]["satirlar"]:
            bek = ", ".join(b.replace("madde:", "") for b in r["beklenen"])
            bul = (r["bulunan"] or "").replace("madde:", "") or (r["hata"] and "hata") or "(hangi madde diye sordu)"
            satir.append(f"| {r['kod']} | {bek} | {bul} | {'✓' if r['dogru'] else '✗'} | {r['ms'] / 1000:.1f} sn |")
    if "duvar" in s:
        satir += ["", "## 3. Kırmızı Duvar doğruluğu", "",
                  "Hedef madde seçiliyken komut proje ekranının akışından geçirildi.", "",
                  "| Vaka | Beklenen | Sonuç | İhlal edilen üst norm | Süre | Gerekçe (kısaltılmış) |",
                  "|---|---|---|---|---|---|"]
        for r in s["duvar"]["satirlar"]:
            sonuc_y = ("✓ " if r["dogru"] else "✗ ") + {"RED_WALL_BLOCKED": "Kırmızı Duvar", "DRAFT_UPDATED": "taslak",
                                                        "REVIEW_DRAFT_READY": "taslak"}.get(r["eylem"], r["eylem"] or "-")
            ger = r["gerekce"][:160].replace("|", "/")
            satir.append(f"| {r['kod']} | {r['beklenen']} | {sonuc_y} | {(r['ihlal'] or '-').replace('madde:', '')} | "
                         f"{r['ms'] / 1000:.0f} sn | {ger} |")
    if "yok" in s:
        satir += ["", "## 4. Kütüphanede olmayan konular", "", "| Vaka | Soru | Sonuç | Cevap (kısaltılmış) |", "|---|---|---|---|"]
        for r in s["yok"]["satirlar"]:
            cev = r["cevap"][:160].replace("|", "/").replace("\n", " ")
            satir.append(f"| {r['kod']} | {r['soru']} | {'✓' if r['dogru'] else '✗'} | {cev} |")
    cikti.parent.mkdir(parents=True, exist_ok=True)
    cikti.write_text("\n".join(satir) + "\n", encoding="utf-8")
    cikti.with_suffix(".json").write_text(json.dumps(sonuc, ensure_ascii=False, indent=2), encoding="utf-8")


def main() -> int:
    ap = argparse.ArgumentParser(description="Soru seti ile sistem değerlendirmesi")
    ap.add_argument("--bolum", default="arama,hedef,duvar,yok", help="virgülle: arama, hedef, duvar, yok")
    ap.add_argument("--sadece", default="", help="virgülle vaka kodları (ör. TA11,TD23)")
    ap.add_argument("--tekrar", type=int, default=1)
    ap.add_argument("--cikti", default="")
    ap.add_argument("--soru-seti", required=True, help="JSON soru seti (ör. docs/ostim_soru_seti.json)")
    ap.add_argument("--kume", default="gelistirme", choices=["gelistirme", "ayrilmis"], help="soru setinin hangi yarısı")
    ap.add_argument("--elle-baglar-kapali", action="store_true", help="elle yazılmış madde bağları olmadan ölç")
    ap.add_argument("--devam", action="store_true", help="yarım kalan ölçümü aynı koşullarda sürdür")
    ap.add_argument("--onaysiz", action="store_true", help="onaylanmamış soruları da çalıştır (doğruluk ölçümü sayılmaz)")
    args = ap.parse_args()

    bolumler = {b.strip() for b in args.bolum.split(",") if b.strip()}
    secim = {k.strip().upper() for k in args.sadece.split(",") if k.strip()}
    kume = [q for q in SORU_SETI["sorular"] if q["kume"] == args.kume and (not secim or q["kod"] in secim)]
    secilen = [q for q in kume if args.onaysiz or q["durum"] == "onaylandı"]
    onaysiz = sum(q["durum"] != "onaylandı" for q in secilen)
    print(f"{len(kume)} sorudan {len(secilen)} tanesi çalışacak; {len(kume) - len(secilen)} soru onay bekliyor.")
    if not secilen:
        return 1
    arama_sorulari = [{"kod": q["kod"], "q": q["soru"], "beklenen": q["beklenen"]} for q in secilen if q["bolum"] == "arama"]
    yok_sorulari = [{"kod": q["kod"], "komut": q["soru"]} for q in secilen if q["bolum"] == "yok"]
    vakalar = [{"kod": q["kod"], "komut": q["soru"], "hedef": q["beklenen"], "duvar": q.get("duvar"),
                "hedef_olcumu": q["bolum"] == "hedef"} for q in secilen if q["bolum"] in ("hedef", "duvar")]
    bolumler &= {q["bolum"] for q in secilen}

    llm = EvrenLLMClient()
    retriever = HybridRetriever()
    loader = DraftSessionManager().doc_loader
    assert retriever.corpus is loader, "arama ve taslak aynı kütüphaneyi kullanmalı"
    cikan_bag = elle_baglari_kapat(loader) if args.elle_baglar_kapali else 0
    dusunen = [a for a in model_settings.THINKING_STEP_INFO if model_settings.thinking_enabled(a)]
    print(f"Model: {llm.model_llm} | düşünen adımlar: {', '.join(dusunen) or 'yok'} | kapatılan elle bağ: {cikan_bag}")
    eksik = [h for v in vakalar for h in v["hedef"] if not loader.get_article(h)]
    if eksik:
        print("Külliyatta bulunmayan hedef maddeler:", ", ".join(sorted(set(eksik))))
        return 1

    sonuc: Dict[str, Any] = {
        "tarih": datetime.now().strftime("%d.%m.%Y %H:%M"),
        "surum": APP_VERSION,
        "model": llm.model_llm,
        "tekrar": args.tekrar,
        "dusunen_adimlar": dusunen,
        "kapatilan_elle_bag": cikan_bag,
        "kaynak": args.soru_seti,
        "kume": args.kume,
        "onaysiz": onaysiz,
    }
    cikti = Path(args.cikti or (PROJECT_ROOT / "docs" / f"{Path(args.soru_seti).stem}_sonuclari.md"))
    cikti.parent.mkdir(parents=True, exist_ok=True)
    kosul = {"model": llm.model_llm, "surum": varsayilan_kutuphane().surum, "kutuphane": varsayilan_kutuphane().id, "kod": kod_ozeti(),
             "kume": args.kume, "tekrar": args.tekrar, "kapatilan_elle_bag": cikan_bag, "soru_seti": args.soru_seti}
    sonuc["kosul"] = kosul
    KAYIT.ac(cikti.with_suffix(".ara.jsonl"), kosul, args.devam)
    httpx.Client.send = _bekleyen_gonder
    t0 = time.perf_counter()
    if "arama" in bolumler:
        sonuc["arama"] = olc_arama(retriever, args.tekrar, arama_sorulari)
    if "hedef" in bolumler:
        sonuc["hedef"] = olc_hedef(llm, retriever, vakalar, args.tekrar)
    if "duvar" in bolumler:
        sonuc["duvar"] = olc_duvar(llm, retriever, vakalar, args.tekrar)
    if "yok" in bolumler and yok_sorulari:
        sonuc["yok"] = olc_yok(llm, retriever, yok_sorulari, args.tekrar)
    sonuc["toplam_sure_sn"] = round(time.perf_counter() - t0 - SAYAC["bekleme_sn"])
    sonuc["token"] = sum(r.get("token", 0) for b in ("arama", "hedef", "duvar", "yok") if b in sonuc for r in sonuc[b]["satirlar"])
    rapor_yaz(sonuc, cikti)
    print(f"\nRapor: {cikti}  ({sonuc['toplam_sure_sn']} sn, {sonuc['token']:,} token)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
