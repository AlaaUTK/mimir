"""
Eş madde akışı için LLM'siz test (src/agents/test_es_madde.py).

Senaryo: ODTÜ Lisans m.31'de başarısızlık sınırı 2,00 → 2,50. m.30 ve m.32 aynı sınırı içerir ama
m.31'e atıf yapmaz; eş madde olarak önerilmelidir. LLM elemesi sahte bir karar fonksiyonuyla sabitlenir.
Çalıştırma:  python -m src.agents.test_es_madde
"""

from __future__ import annotations

import os as _ortam

_ortam.environ.setdefault("VARSAYILAN_KUTUPHANE", "odtu")  # sorular ve beklenen maddeler bu kütüphaneye göre yazılmıştır

import os
import sys
from pathlib import Path
from typing import Any, List

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.agents.test_degisiklik_akisi import build  # noqa: E402

# test_degisiklik_akisi eş madde aşamasını kapatır; bu test aşamayı sınar
os.environ["MEVZUAT_ES_MADDE"] = "1"

from src.agents.final_check import find_related_candidates  # noqa: E402
from src.agents.peer_article_agent import changed_values, collect_candidates, text_has_value  # noqa: E402
from src.agents.session_state import ES_MADDE, DraftSessionManager  # noqa: E402

M30, M31, M32, M26 = (f"madde:odtu_lisans_m{n}" for n in (30, 31, 32, 26))
results: List[tuple] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    results.append((name, cond))
    print(f"  [{'GEÇTİ' if cond else 'KALDI'}] {name}" + (f" — {detail}" if detail and not cond else ""))


def approve_primary(orch: Any) -> str:
    orch._ensure_article_and_context_loaded(target_madde_id=M31, search_query=M31)  # noqa: SLF001
    orig = orch.session.get_original_version(M31).draft_text
    orch.session.apply_edit_for_article(M31, "Başarısızlık sınırını 2,00'dan 2,50'ye yükselt.", orig.replace("2,00", "2,50"))
    orch.session.record_article_decision("ONAYLANDI")
    return orig


def fake_judge(primary: Any, candidates: List[dict]) -> dict:
    yes = {M30: "\"en az 2,00\" başarılı öğrenci eşiği.", M32: "\"2,00'ın altında\" sınamalı statü eşiği."}
    return {c["madde_id"]: {"gerekli": c["madde_id"] in yes, "gerekce": yes.get(c["madde_id"], "")} for c in candidates}


def main() -> int:
    print("=" * 80)
    print("EŞ MADDE AKIŞI TESTİ")
    print("=" * 80)

    print("\n[1] Değer çıkarımı")
    check("2,00 → 2,50: değişen değer 2,00", changed_values("en az 2,00 olan", "en az 2,50 olan") == ["2,00"])
    check("2.00 ve 2,00 aynı sayılır", text_has_value("ortalaması 2.00'ın altında", "2,00"))
    check("12,00 içinde 2,00 aranmaz", not text_has_value("ücret 12,00 TL", "2,00"))

    print("\n[2] Ana madde onayı → eş madde aşaması")
    orch = build()
    s = orch.session
    orig31 = approve_primary(orch)
    check("Aşama ARANIYOR", s.peer_phase == "ARANIYOR", s.peer_phase)
    check("Bağlı madde kuyruğu henüz kurulmadı", s.cascade_queue == [])
    check("İş bitmiş sayılmıyor (6. adıma geçilmez)", not s.is_all_cascade_completed())

    print("\n[3] Aday toplama ve öneriler")
    prep = orch.prepare_peer_search()
    check("Tarama girdileri hazır", prep is not None and prep["primary_id"] == M31)
    check("Talimat ana maddeden alınır", "2,50" in (prep or {}).get("talimat", ""), (prep or {}).get("talimat", ""))
    cands = collect_candidates(M31, prep["eski"], prep["yeni"], prep["talimat"], s.doc_loader, None, prep["exclude"], s.doc_loader.is_locked)
    cand_ids = [c["madde_id"] for c in cands]
    check("m.30, m.32 ve m.26 aday (aynı değer)", {M30, M32, M26} <= set(cand_ids), str(cand_ids))
    check("Ana madde aday değil", M31 not in cand_ids)
    check("Aynı belgedekiler önce gelir", all(c["ayni_belge"] for c in cands[:3]))
    orch.peer_agent.judge = fake_judge
    found = orch.run_peer_search(prep)
    sug_ids = [x["madde_id"] for x in found["suggestions"]]
    check("Öneriler: m.30 ve m.32 (m.26 elendi)", sug_ids == [M30, M32], str(sug_ids))
    added = s.add_peer_suggestions(found["suggestions"])
    check("Kuyruğa ONERI olarak eklendi", [(q.madde_id, q.status, q.iliski_tipi) for q in s.cascade_queue] ==
          [(M30, "ONERI", ES_MADDE), (M32, "ONERI", ES_MADDE)])
    check("Eş maddeler ana maddeyle aynı seviye (depth 0)", all(q.depth == 0 for q in added))
    check("Aşama SORULUYOR, ilk öneri açık", s.peer_phase == "SORULUYOR" and s.active_madde_id == M30)
    check("Öneri aşamasında taslak yazılmamış", len(s.version_stacks.get(M30, [])) <= 1)

    print("\n[4] Kullanıcı cevap vermeden onaylanamaz")
    try:
        s.record_article_decision("ONAYLANDI")
        check("ONERI durumundaki madde onaylanamaz", False)
    except ValueError:
        check("ONERI durumundaki madde onaylanamaz", True)

    print("\n[5] m.30: Evet → taslak → onay")
    res = s.decide_peer(M30, True)
    check("Evet: madde açıldı, taslak isteniyor", res["needs_adaptation_for"] == M30 and s._queue_item(M30).status == "DUZENLENIYOR")
    p30 = orch.prepare_cascade_adaptation_inputs(cascade_target_id=M30)
    check("Eş madde talimatı ana maddenin talimatını taşır", p30["is_peer"] and "eş maddesi" in p30["cascade_instruction"]
          and "2,50" in p30["cascade_instruction"], p30["cascade_instruction"][:200])
    orig30 = p30["orig_text"]
    s.apply_edit_for_article(M30, "[Eş Madde] test", orig30.replace("2,00", "2,50"))
    dec = s.record_article_decision("ONAYLANDI")
    check("m.30 onaylandı, aşama sürüyor (m.32 bekliyor)", s._queue_item(M30).status == "ONAYLANDI" and s.peer_phase == "SORULUYOR")
    check("Sıradaki öneri (m.32) açıldı, durumu değişmedi", s.active_madde_id == M32 and s._queue_item(M32).status == "ONERI"
          and dec["needs_llm_adaptation_for"] is None)
    check("Eş madde paket kararında ES_MADDE", s.package_decisions[M30]["iliski_tipi"] == ES_MADDE)

    print("\n[6] m.32: Hayır → aşama biter, bağlı maddeler kurulur")
    snap_mid = s.export_session_snapshot()
    res = s.decide_peer(M32, False)
    check("Hayır: madde değişmedi, karar kaydedildi", s._queue_item(M32).status == "ONAYLANMADI"
          and s.package_decisions[M32]["decision"] == "ONAYLANMADI")
    check("Aşama BITTI", res["phase_finished"] and s.peer_phase == "BITTI")
    peers = [q.madde_id for q in s.cascade_queue if q.iliski_tipi == ES_MADDE]
    check("Eş maddeler kuyrukta en önde korunur", peers == [M30, M32] and [q.madde_id for q in s.cascade_queue[:2]] == peers)
    others = [q for q in s.cascade_queue if q.iliski_tipi != ES_MADDE]
    check("Bağlı maddeler ana madde ya da onaylanan eş maddeye bağlı",
          all(q.parent_madde_id in (M31, M30) for q in others if q.depth == 1), str([(q.madde_id, q.parent_madde_id) for q in others]))
    check("Reddedilen eş maddenin bağlı maddesi eklenmez", all(q.parent_madde_id != M32 for q in others))

    print("\n[7] Kayıt / yükleme")
    s2 = DraftSessionManager(doc_loader=s.doc_loader, exports_dir=s.exports_dir)
    s2.load_session_snapshot(snap_mid)
    check("Ara kayıt: aşama ve öneri durumu korunur", s2.peer_phase == "SORULUYOR" and s2._queue_item(M32).status == "ONERI")
    old = dict(snap_mid)
    old.pop("peer_phase")
    s2.load_session_snapshot(old)
    check("Eski kayıt (aşama bilgisi yok): BITTI sayılır", s2.peer_phase == "BITTI")

    print("\n[8] Öneri yoksa doğrudan bağlı maddelere geçilir")
    orch2 = build()
    approve_primary(orch2)
    orch2.session.add_peer_suggestions([])
    check("Boş öneri: aşama BITTI", orch2.session.peer_phase == "BITTI")

    print("\n[9] Ayar kapalıysa eş madde aşaması atlanır")
    os.environ["MEVZUAT_ES_MADDE"] = "0"
    orch3 = build()
    approve_primary(orch3)
    check("Aşama doğrudan BITTI", orch3.session.peer_phase == "BITTI")
    os.environ["MEVZUAT_ES_MADDE"] = "1"

    print("\n[10] Son kontrol: kararı verilen eş maddeler 'ilgili madde' olarak tekrar çıkmaz")

    class _R:
        def _vector_search(self, q: str, top_k: int = 15) -> list:
            return [{"madde_id": M32, "vektor_skoru": 0.9}, {"madde_id": M26, "vektor_skoru": 0.9}]

    changed = [{"madde_id": M31, "etiket": "Lisans m.31", "original_text": orig31, "final_text": orig31.replace("2,00", "2,50")}]
    rel_all = [r["madde_id"] for r in find_related_candidates(changed, _R(), s.doc_loader, [])]
    rel_ex = [r["madde_id"] for r in find_related_candidates(changed, _R(), s.doc_loader, [], exclude_ids={M32})]
    check("Dışlama yokken m.32 listelenir", M32 in rel_all, str(rel_all))
    check("Dışlamayla m.32 listelenmez, m.26 kalır", M32 not in rel_ex and M26 in rel_ex, str(rel_ex))

    passed = sum(1 for _, ok in results if ok)
    print("\n" + "-" * 80)
    print(f"{passed}/{len(results)} kontrol geçti.")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
