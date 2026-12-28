"""
Etkileşimli son kontrol için LLM'siz test (src/agents/test_son_kontrol_etkilesimli.py).

Senaryo: ODTÜ Lisans m.31'de başarısızlık sınırı 2,00 → 2,50 onaylanır, bağlı maddelere karar verilir
(6. adım). Son kontrol bulguları üzerinde:
  - "Değişiklik paketine ekle": not Word çıktısına düşer, madde değişmez
  - "Kalsın": madde sonraki kontrollerde önerilmez
  - "Maddeyi düzenle / Değiştir": onay aşamasına dönülür, yalnızca o madde yeniden yazılır;
    onay → ikinci değişiklik kaydedilir, ret → ilk değişiklik (ya da yürürlükteki metin) kalır
Taslak ve denetim sahte bileşenlerle yapılır.
Çalıştırma:  python -m src.agents.test_son_kontrol_etkilesimli
"""

from __future__ import annotations

import os as _ortam

_ortam.environ.setdefault("VARSAYILAN_KUTUPHANE", "odtu")  # sorular ve beklenen maddeler bu kütüphaneye göre yazılmıştır

import json
import sys
from pathlib import Path
from typing import Any, List

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.agents.test_degisiklik_akisi import YASAK_IFADE, build  # noqa: E402  (eş madde aşamasını kapatır)

from docx import Document  # noqa: E402

from src.agents.orchestrator import full_check as so  # noqa: E402  (son incelemeyi çağıran modül)
from src.agents.final_check import ConsistencyFinding, FinalReviewOutput, ArticleVerdict, run_final_review  # noqa: E402
from src.agents.session_state import SON_KONTROL, DraftSessionManager  # noqa: E402

M30, M31, M32 = (f"madde:odtu_lisans_m{n}" for n in (30, 31, 32))
LOCKED = "madde:kanun_2547_m44"
results: List[tuple] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    results.append((name, cond))
    print(f"  [{'GEÇTİ' if cond else 'KALDI'}] {name}" + (f" — {detail}" if detail and not cond else ""))


def raises(fn: Any) -> bool:
    try:
        fn()
    except ValueError:
        return True
    return False


def finish_cascade(s: DraftSessionManager) -> None:
    """Bekleyen bütün bağlı maddelerde orijinal metni korur (6. adıma geçmek için)."""
    while not s.is_all_cascade_completed():
        q = next(i for i in s.cascade_queue if i.status not in ("ONAYLANDI", "ONAYLANMADI"))
        s.open_article(q.madde_id)
        s.cascade_active_pos = s.cascade_queue.index(q)
        s.record_article_decision("ONAYLANMADI")


def docx_text(path: str) -> str:
    d = Document(path)
    parts = [p.text for p in d.paragraphs]
    for t in d.tables:
        for row in t.rows:
            parts += [c.text for c in row.cells]
    return "\n".join(parts)


def draft(orch: Any) -> None:
    prep = orch.prepare_review_edit_inputs()
    out, rep = orch.run_review_draft(prep)
    orch.finalize_review_draft(prep, out, rep)


def api_checks() -> None:
    import tempfile

    import app.user_sessions as us
    from fastapi import HTTPException
    from app.api import deps, schemas
    from app.api.routers import review as review_api
    from src.agents.test_degisiklik_akisi import FakeAuditor, FakeDrafter

    with tempfile.TemporaryDirectory() as tmp:
        old_dir = us.USERS_DATA_DIR
        us.USERS_DATA_DIR = Path(tmp)
        try:
            ws = deps.registry.get({"id": 990002, "email": "test2@example.com", "full_name": "Test", "role": "kullanici"})
            ws.new_project()
            ws.orchestrator.drafter_agent = FakeDrafter()
            ws.orchestrator.conflict_auditor = FakeAuditor()
            s = ws.session
            ws.orchestrator._ensure_article_and_context_loaded(target_madde_id=M31, search_query=M31)  # noqa: SLF001
            o = s.get_original_version(M31).draft_text
            s.apply_edit_for_article(M31, "2,50 yap", o.replace("2,00", "2,50"))
            s.record_article_decision("ONAYLANDI")
            finish_cascade(s)
            ws.autosave()

            st = review_api.post_review_note(schemas.ReviewNoteRequest(
                anahtar="tutarlilik|x|fark", aciklama="İfade farkı", etiket="m.30 ↔ m.31", kaynak="tutarlilik"), ws)
            check("API not: durumda review_notes var", len(st["review_notes"]) == 1)

            st = review_api.post_review_edit(schemas.ReviewEditRequest(madde_id=M30, gerekce="2,00 kaldı", kaynak="ilgili"), ws)
            re_ = st.get("review_edit") or {}
            check("API düzenle: taslak hazır, onay aşamasına dönüldü",
                  re_.get("draft_ready") and not st["all_cascade_completed"] and st["active_madde_id"] == M30
                  and st["last_turn"]["turn_action"] == "REVIEW_DRAFT_READY", str(re_))
            check("API düzenle: istemciye geri dönüş verisi gönderilmez", "stack" not in re_ and "full_check_report" not in re_)
            st = review_api.post_review_edit(schemas.ReviewEditRequest(
                madde_id=M30, gerekce="2,00 kaldı", kaynak="ilgili", talimat="ilk fıkrayı koru"), ws)
            check("API yorumlu yeni taslak: yeni sürüm, yorum sürüm notunda",
                  len(st["versions"]) == 3 and "ilk fıkrayı koru" in st["versions"][-1]["user_instruction"], str(len(st["versions"])))
            st = review_api.post_review_decision(schemas.ReviewDecisionRequest(accept=False), ws)
            check("API ret: 6. adım, düzeltme kapandı", st["all_cascade_completed"] and st["review_edit"] is None
                  and M30 in st["review_kept"])

            def boom(**_: Any) -> Any:
                raise RuntimeError("EvrenLLMClient: geçersiz yanıt")
            ws.orchestrator.drafter_agent.draft_incremental = boom
            try:
                review_api.post_review_edit(schemas.ReviewEditRequest(madde_id=M32, gerekce="x"), ws)
                check("API LLM hatası iletilir", False)
            except RuntimeError:
                check("API LLM hatası iletilir", True)
            check("API LLM hatası: düzeltme açılmadan önceki duruma dönülür",
                  s.review_edit is None and s._queue_item(M32) is None and s.is_all_cascade_completed()  # noqa: SLF001
                  and M32 not in s.review_kept and not ws.review_drafting)

            ws.orchestrator.drafter_agent = FakeDrafter()
            review_api.post_review_edit(schemas.ReviewEditRequest(madde_id=M30, gerekce="2,00 kaldı", kaynak="ilgili"), ws)
            st = review_api.post_review_decision(schemas.ReviewDecisionRequest(accept=True), ws)
            check("API onay: pakete yazıldı", st["package_decisions"][M30]["decision"] == "ONAYLANDI"
                  and st["review_edit"] is None and "full_check_stale" in st)
            try:
                review_api.post_review_decision(schemas.ReviewDecisionRequest(accept=True), ws)
                check("API: açık düzeltme yokken karar reddedilir", False)
            except ValueError:
                check("API: açık düzeltme yokken karar reddedilir", True)
            st = review_api.post_review_batch(schemas.ReviewBatchRequest(items=[
                schemas.ReviewBatchItem(madde_id=M32, gerekce="g"), schemas.ReviewBatchItem(madde_id=LOCKED)]), ws)
            check("API toplu: sıra istemciye gider", [x["madde_id"] for x in st["review_queue"]] == [M32])
            st = review_api.post_review_batch(schemas.ReviewBatchRequest(items=[]), ws)
            check("API toplu: iptal", st["review_queue"] == [])
            try:
                review_api.post_review_batch(schemas.ReviewBatchRequest(items=[schemas.ReviewBatchItem(madde_id=LOCKED)]), ws)
                check("API toplu: düzenlenecek madde yoksa 400", False)
            except HTTPException as exc:
                check("API toplu: düzenlenecek madde yoksa 400", exc.status_code == 400)
            st = review_api.post_review_keep(schemas.ReviewKeepRequest(madde_id=M32, etiket="m.32"), ws)
            check("API kalsın: kaydedildi", M32 in st["review_kept"])
            st = review_api.post_review_keep(schemas.ReviewKeepRequest(madde_id=M32, undo=True), ws)
            check("API kalsın geri al", M32 not in st["review_kept"])

            # Toplu düzenleme: arka planda önceden yazım
            M6 = "madde:odtu_lisans_m6"
            fd = FakeDrafter()
            ws.orchestrator.drafter_agent = fd
            review_api.post_review_batch(schemas.ReviewBatchRequest(items=[
                schemas.ReviewBatchItem(madde_id=M32, gerekce="g32"), schemas.ReviewBatchItem(madde_id=M6, gerekce="g6"),
                schemas.ReviewBatchItem(madde_id=M30, gerekce="g30")]), ws)
            st = review_api.post_review_prefetch(ws)
            check("API ön yazım: ilk maddeyi ön plan açar, arka plan ikinciyi yazar; oturum değişmez",
                  st["review_prefetched"] == [M6] and st["review_edit"] is None and st["all_cascade_completed"]
                  and fd.calls == 1 and st["review_prefetching"] == [], str(st["review_prefetched"]))
            st = review_api.post_review_prefetch(ws)
            st = review_api.post_review_prefetch(ws)
            check("API ön yazım: sıradaki de hazır, yapılacak iş kalmayınca LLM çağrılmaz",
                  sorted(st["review_prefetched"]) == sorted([M6, M30]) and fd.calls == 2)
            st = review_api.post_review_edit(schemas.ReviewEditRequest(madde_id=M32, gerekce="g32", kaynak="ilgili"), ws)
            check("API ön yazım: hazır olmayan madde normal yoldan yazılır",
                  fd.calls == 3 and st["review_edit"]["draft_ready"] and "arka planda" not in st["last_turn"]["status_message"])
            review_api.post_review_decision(schemas.ReviewDecisionRequest(accept=False), ws)
            st = review_api.post_review_edit(schemas.ReviewEditRequest(madde_id=M6, gerekce="g6", kaynak="ilgili"), ws)
            check("API ön yazım: sıradaki madde açılınca hazır taslak LLM beklemeden gösterilir",
                  fd.calls == 3 and st["review_edit"]["draft_ready"] and "arka planda" in st["last_turn"]["status_message"]
                  and st["review_prefetched"] == [M30] and "[ek 1]" in ws.session.get_current_version(M6).draft_text,
                  st["last_turn"]["status_message"])
            review_api.post_review_decision(schemas.ReviewDecisionRequest(accept=False), ws)
            ws.session.review_prefetch[M30]["base_text"] = "eski metin"  # madde bu arada değişmiş gibi
            st = review_api.post_review_edit(schemas.ReviewEditRequest(madde_id=M30, gerekce="g30", kaynak="ilgili"), ws)
            check("API ön yazım: madde metni değişmişse hazır taslak atılır, yeniden yazılır",
                  fd.calls == 4 and st["review_edit"]["draft_ready"] and st["review_prefetched"] == [])
            review_api.post_review_decision(schemas.ReviewDecisionRequest(accept=False), ws)
            for mid in (M32, M6, M30):
                review_api.post_review_keep(schemas.ReviewKeepRequest(madde_id=mid, undo=True), ws)
            review_api.post_review_batch(schemas.ReviewBatchRequest(items=[
                schemas.ReviewBatchItem(madde_id=M32, gerekce="g32"), schemas.ReviewBatchItem(madde_id=M6, gerekce="g6")]), ws)
            st = review_api.post_review_prefetch(ws)
            check("API ön yazım: hazır taslak istemci durumunda", st["review_prefetched"] == [M6])
            st = review_api.post_review_batch(schemas.ReviewBatchRequest(items=[]), ws)
            check("API ön yazım: toplu düzenleme iptal edilince hazır taslaklar atılır", st["review_prefetched"] == [])
            ws.open_project(ws.current_project_id)
            check("API: notlar ve kararlar proje kaydından geri yüklenir",
                  len(ws.session.review_notes) == 1 and ws.session.package_decisions[M30]["son_kontrol"])
        finally:
            us.USERS_DATA_DIR = old_dir


def main() -> int:
    print("=" * 80)
    print("ETKİLEŞİMLİ SON KONTROL TESTİ")
    print("=" * 80)

    orch = build()
    s = orch.session
    orch._ensure_article_and_context_loaded(target_madde_id=M31, search_query=M31)  # noqa: SLF001
    orig31 = s.get_original_version(M31).draft_text
    s.apply_edit_for_article(M31, "Başarısızlık sınırını 2,50 yap.", orig31.replace("2,00", "2,50"))
    s.record_article_decision("ONAYLANDI")
    finish_cascade(s)
    check("Hazırlık: bütün kararlar verildi (6. adım)", s.is_all_cascade_completed())
    queue_before = [q.madde_id for q in s.cascade_queue]
    check("m.30 kuyrukta değil (atıfı olmayan ilgili madde)", M30 not in queue_before, str(queue_before))
    fake_report = {"final_review": {"ilgili_maddeler": [{"madde_id": M30}]}, "isaret": 1}
    s.full_check_report = fake_report

    print("\n[1] Değişiklik paketine ekle (not)")
    note = {"anahtar": f"ilgili|{M30}|2,00 kaldı", "kaynak": "ilgili", "madde_id": M30,
            "etiket": "Lisans m.30", "aciklama": "m.30'da 2,00 başarı eşiği hâlâ geçiyor."}
    check("Not eklendi", s.add_review_note(note) and len(s.review_notes) == 1)
    check("Aynı not ikinci kez eklenmez", s.add_review_note(note) is False and len(s.review_notes) == 1)
    check("Not madde metnini değiştirmez", M30 not in s.package_decisions and M30 not in s.version_stacks)
    check("Çıktılar eskidi olarak işaretlendi", s.exports_dirty)
    s.ensure_exports()
    txt = docx_text(s.consolidated_docx_path)
    check("Word'de 'SON KONTROL NOTLARI' bölümü ve not metni var",
          "SON KONTROL NOTLARI" in txt and "2,00 başarı eşiği hâlâ geçiyor" in txt)
    check("Boş açıklamalı not reddedilir", raises(lambda: s.add_review_note({"anahtar": "x", "aciklama": " "})))
    check("Not çıkarılır", s.remove_review_note(note["anahtar"]) and s.review_notes == [] and s.exports_dirty)
    s.add_review_note(note)

    print("\n[2] Kalsın → sonraki kontrolde önerilmez")
    s.keep_review_article(M32, "Lisans m.32", "ilgisiz")
    captured = {}
    real = so.run_final_review

    def spy(*a: Any, **kw: Any) -> dict:
        captured["exclude"] = set(kw.get("exclude_ids") or ())
        return {"bozuk_atiflar": [], "ilgili_maddeler": [], "madde_degerlendirmeleri": [], "tutarlilik_bulgulari": [],
                "genel_degerlendirme": "", "llm_durumu": "YAPILMADI", "aday_sayisi": 0, "sorun_sayisi": 0, "sure_sn": 0.0}
    so.run_final_review = spy
    try:
        items = [{"madde_id": M31, "mevzuat_adi": "Lisans", "madde_no": "31", "decision": "ONAYLANDI",
                  "original_text": orig31, "final_text": orig31.replace("2,00", "2,50")}]
        orch._run_final_review(items, [])  # noqa: SLF001
    finally:
        so.run_final_review = real
    check("'Kalsın' denen madde ilgili madde aramasından dışlanır", M32 in captured.get("exclude", set()))
    s.unkeep_review_article(M32)
    check("'Kalsın' geri alınır", M32 not in s.review_kept)

    print("\n[3] Değişmemiş madde (m.30): Değiştir → ret")
    check("Kanun maddesi düzenlenemez", raises(lambda: s.start_review_edit(LOCKED, "x")))
    s.start_review_edit(M30, "m.30'da 2,00 başarı eşiği kaldı; 2,50 ile uyumlu hâle getirilmeli.", "ilgili")
    item = s._queue_item(M30)  # noqa: SLF001
    check("Proje onay aşamasına döndü (6. adımdan çıkıldı)", not s.is_all_cascade_completed())
    check("Madde kuyruğa SON_KONTROL olarak eklendi ve açıldı",
          item is not None and item.iliski_tipi == SON_KONTROL and item.status == "DUZENLENIYOR" and s.active_madde_id == M30)
    check("Eski son kontrol raporu gizlendi", s.full_check_report is None)
    check("İkinci düzeltme aynı anda açılamaz", raises(lambda: s.start_review_edit(M31, "x")))
    prep = orch.prepare_review_edit_inputs()
    check("Talimat bulguyu taşır", "2,00 başarı eşiği kaldı" in prep["cascade_instruction"])
    check("Bağlamda ana maddenin YENİ metni var",
          any(c["madde_id"] == M31 and "2,50" in c["tam_metin"] for c in prep["ctx_bundle"]["context_articles"]))
    check("Taslak hazır olmadan onaylanamaz", raises(lambda: s.finish_review_edit(True)))
    draft(orch)
    check("Yeni taslak v1 olarak eklendi", len(s.version_stacks[M30]) == 2 and s.review_edit["draft_ready"])
    check("Düzeltme açıkken normal karar düğmesi reddedilir", raises(lambda: s.record_article_decision("ONAYLANDI")))
    snap = s.export_session_snapshot()
    s.finish_review_edit(False)
    check("Ret: madde kuyruktan çıktı, taslak silindi", s._queue_item(M30) is None and M30 not in s.version_stacks)  # noqa: SLF001
    check("Ret: 6. adıma dönüldü, önceki rapor geri geldi", s.is_all_cascade_completed() and s.full_check_report is fake_report)
    check("Ret: madde 'kalsın' sayıldı (tekrar önerilmez)", M30 in s.review_kept)
    check("Ret: kuyruk eski hâlinde", [q.madde_id for q in s.cascade_queue] == queue_before)

    print("\n[4] Kayıt / yükleme (düzeltme açıkken)")
    s2 = DraftSessionManager(doc_loader=s.doc_loader, exports_dir=s.exports_dir)
    s2.load_session_snapshot(snap)
    check("Açık düzeltme yüklenir", (s2.review_edit or {}).get("madde_id") == M30 and not s2.is_all_cascade_completed())
    s2.finish_review_edit(False)
    check("Yüklenen kayıtta ret de eski hâle döner", s2._queue_item(M30) is None and s2.is_all_cascade_completed())  # noqa: SLF001
    old = dict(snap)
    for k in ("review_notes", "review_kept", "review_edit"):
        old.pop(k)
    s2.load_session_snapshot(old)
    check("Eski kayıt (alanlar yok) sorunsuz açılır", s2.review_notes == [] and s2.review_edit is None)

    print("\n[5] Değişmemiş madde (m.30): Değiştir → onay")
    s.start_review_edit(M30, "m.30'da 2,00 başarı eşiği kaldı.", "ilgili")
    draft(orch)
    new30 = s.get_current_version(M30).draft_text
    res = s.finish_review_edit(True)
    dec = s.package_decisions.get(M30) or {}
    check("Onay: pakete ONAYLANDI olarak yazıldı", dec.get("decision") == "ONAYLANDI" and dec.get("proposed_text") == new30)
    check("Onay: son kontrol işareti ve gerekçesi var", dec.get("son_kontrol") and "2,00" in dec.get("son_kontrol_gerekce", ""))
    check("Onay: ilişki tipi SON_KONTROL, kuyruk kaydı onaylandı",
          dec.get("iliski_tipi") == SON_KONTROL and s._queue_item(M30).status == "ONAYLANDI")  # noqa: SLF001
    check("Onay: 'kalsın' kaydı kalktı", M30 not in s.review_kept)
    check("Onay: son kontrol kendiliğinden yapılmaz, eski rapor 'güncel değil' olarak kalır",
          s.full_check_report is fake_report and s.full_check_stale)
    check("Onay: bağlı maddeleri listeye eklendi ya da yok", isinstance(res["added_children"], list))
    finish_cascade(s)
    check("Bağlı madde kararlarından sonra da eski rapor kalır", s.full_check_report is fake_report and s.full_check_stale)
    s3 = DraftSessionManager(doc_loader=s.doc_loader, exports_dir=s.exports_dir)
    s3.load_session_snapshot(s.export_session_snapshot())
    check("'Güncel değil' işareti proje kaydında saklanır", s3.full_check_stale and s3.full_check_report is not None)
    s.ensure_exports()
    check("Word'de 'SON KONTROLDE DÜZENLENEN MADDE' etiketi var", "SON KONTROLDE DÜZENLENEN MADDE" in docx_text(s.consolidated_docx_path))
    s.init_cascade_queue_for_primary()
    check("Kuyruk yeniden kurulsa da son kontrol maddesi kaybolmaz", s._queue_item(M30) is not None)  # noqa: SLF001

    print("\n[6] Değişmiş ana madde (m.31): ikinci değişiklik → ret / onay")
    first31 = s.package_decisions[M31]["proposed_text"]
    n_before = len(s.version_stacks[M31])
    s.start_review_edit(M31, "Tutarlılık: m.30 ile aynı ifade kullanılmalı.", "tutarlilik")
    check("Taslak onaylanan sürümün üzerine yazılır",
          s.get_current_version(M31).draft_text == first31)
    draft(orch)
    check("İkinci değişiklik yeni sürüm", len(s.version_stacks[M31]) == n_before + 1)
    s.finish_review_edit(False)
    check("Ret: ilk değişiklik kaldı (paket, onaylı sürüm, yığın)",
          s.package_decisions[M31]["proposed_text"] == first31 and s.approved_articles[M31].draft_text == first31
          and len(s.version_stacks[M31]) == n_before and s.package_decisions[M31]["is_primary"])
    s.start_review_edit(M31, "Tutarlılık: m.30 ile aynı ifade kullanılmalı.", "tutarlilik")
    draft(orch)
    second = s.get_current_version(M31).draft_text
    s.finish_review_edit(True)
    check("Onay: ikinci değişiklik kaydedildi, ana madde olarak kaldı",
          s.package_decisions[M31]["proposed_text"] == second != first31 and s.package_decisions[M31]["is_primary"]
          and s.approved_articles[M31].draft_text == second)
    check("Ana madde kuyruğa eklenmedi", s._queue_item(M31) is None and s.is_all_cascade_completed())  # noqa: SLF001

    print("\n[7] Kırmızı Duvar'a takılan düzeltme onaylanamaz")
    s.start_review_edit(M31, "YASAKLI ifade eklensin.", "tutarlilik")
    draft(orch)
    check("Taslak Kırmızı Duvar'a takıldı", s.get_current_version(M31).conflict_level == "BLOKLAYICI_KIRMIZI_DUVAR"
          and YASAK_IFADE in s.get_current_version(M31).draft_text)
    check("Onay reddedilir", raises(lambda: s.finish_review_edit(True)))
    s.finish_review_edit(False)
    check("Ret sonrası onaylı metin değişmedi", s.package_decisions[M31]["proposed_text"] == second)

    print("\n[7b] Son kontrolü yenile")
    check("Ret sonrası rapor hâlâ 'güncel değil'", s.full_check_stale and s.full_check_report is fake_report)
    s.start_review_edit(M31, "x", "tutarlilik")
    s.finish_review_edit(False)
    check("Taslaksız ret de işareti korur", s.full_check_stale and s.full_check_report is fake_report)
    rep = orch.run_full_legislation_check()
    check("Yenileme: yeni rapor, işaret kalktı", s.full_check_report is rep and not s.full_check_stale)
    s.invalidate_full_check()
    check("Güncel rapor değişiklikte yine silinir (eski davranış)", s.full_check_report is None)

    print("\n[7c] Tümünü düzenle (toplu sıra)")
    s.keep_review_article(M32, "Lisans m.32", "ilgisiz")
    q = s.set_review_queue([{"madde_id": M30, "gerekce": "g30", "etiket": "m.30"}, {"madde_id": M32, "gerekce": "g32"},
                            {"madde_id": LOCKED, "gerekce": "x"}, {"madde_id": M30, "gerekce": "tekrar"},
                            {"madde_id": "madde:odtu_lisans_m6", "gerekce": "g6", "etiket": "m.6"}])
    check("Sıra: 'kalsın', kilitli ve tekrar eden maddeler atlanır",
          [x["madde_id"] for x in q] == [M30, "madde:odtu_lisans_m6"], str([x["madde_id"] for x in q]))
    s.start_review_edit(M30, "g30", "ilgili")
    check("Açılan madde sıradan çıkar", [x["madde_id"] for x in s.review_queue] == ["madde:odtu_lisans_m6"])
    check("Düzeltme açıkken yeni sıra başlatılamaz", raises(lambda: s.set_review_queue([{"madde_id": M31}])))
    s3 = DraftSessionManager(doc_loader=s.doc_loader, exports_dir=s.exports_dir)
    s3.load_session_snapshot(s.export_session_snapshot())
    check("Sıra proje kaydında saklanır", [x["madde_id"] for x in s3.review_queue] == ["madde:odtu_lisans_m6"])
    s.finish_review_edit(False)
    check("Karar sonrası sıra korunur (sıradaki madde açılabilir)", len(s.review_queue) == 1 and s.is_all_cascade_completed())
    check("Boş liste sırayı iptal eder", s.set_review_queue([]) == [] and s.review_queue == [])
    s.unkeep_review_article(M32)

    print("\n[7d] Yorumla yeni taslak iste")
    s.start_review_edit(M30, "2,00 eşiği kaldı", "ilgili")
    p0 = orch.prepare_review_edit_inputs(user_note="bunu dikkate alma")
    check("İlk taslakta yorum yok sayılmaz ama yorum talimatı kullanılmaz (taslak yokken)",
          "KULLANICI YORUMU" not in p0["cascade_instruction"])
    draft(orch)
    first_draft = s.get_current_version(M30).draft_text
    n_versions = len(s.version_stacks[M30])
    p1 = orch.prepare_review_edit_inputs(user_note="2. fıkraya dokunma, yalnızca eşiği değiştir")
    check("Yorum talimata girer", "KULLANICI YORUMU" in p1["cascade_instruction"]
          and "2. fıkraya dokunma" in p1["cascade_instruction"] and "2,00 eşiği kaldı" in p1["cascade_instruction"])
    check("Yeni taslak mevcut taslağın üzerine yazılır", p1["current_text"] == first_draft)
    out, rep1 = orch.run_review_draft(p1)
    orch.finalize_review_draft(p1, out, rep1)
    cur = s.get_current_version(M30)
    check("Yorumlu taslak yeni sürüm; sürüm notunda yorum var",
          len(s.version_stacks[M30]) == n_versions + 1 and cur.draft_text.startswith(first_draft)
          and "Kullanıcı yorumu" in cur.user_instruction and "2. fıkraya dokunma" in cur.user_instruction)
    s.finish_review_edit(True)
    check("Yorumlu taslak onaylanınca pakete o metin yazılır", s.package_decisions[M30]["proposed_text"] == cur.draft_text)

    print("\n[7e] Toplu düzenleme: arka planda önceden yazım")
    M6 = "madde:odtu_lisans_m6"
    s.set_review_queue([{"madde_id": M30, "gerekce": "g30"}, {"madde_id": M6, "gerekce": "g6"}])
    before = (sorted(s.version_stacks), dict(s.active_version_index), s.active_madde_id, s.review_edit,
              [x["madde_id"] for x in s.review_queue], s.package_decisions[M30]["proposed_text"])
    entries = {}
    for t in list(s.review_queue):
        pp = orch.prepare_review_edit_inputs(target=t)
        o_, r_ = orch.run_review_draft(pp)
        entries[t["madde_id"]] = orch.review_cache_entry(pp, o_, r_)
    after = (sorted(s.version_stacks), dict(s.active_version_index), s.active_madde_id, s.review_edit,
             [x["madde_id"] for x in s.review_queue], s.package_decisions[M30]["proposed_text"])
    check("Ön yazım oturumu değiştirmez", before == after)
    check("Değişmiş madde (m.30): taslak onaylanan metnin üzerine", entries[M30]["base_text"] == s.package_decisions[M30]["proposed_text"])
    check("Kayıt JSON'a dönüşür ve geri okunur",
          orch.review_from_cache(json.loads(json.dumps(entries[M6])))[0].onerilen_metin == entries[M6]["draft"]["onerilen_metin"])
    s.review_prefetch.update(entries)
    s3 = DraftSessionManager(doc_loader=s.doc_loader, exports_dir=s.exports_dir)
    s3.load_session_snapshot(s.export_session_snapshot())
    check("Hazır taslaklar proje kaydında saklanır", sorted(s3.review_prefetch) == sorted([M30, M6]))
    for mid in (M30, M6):
        s.start_review_edit(mid, entries[mid]["madde_id"], "ilgili")
        check(f"Açılan maddenin metni ön yazımın temel metniyle aynı ({mid.split('_')[-1]})",
              s.get_current_version(mid).draft_text.strip() == entries[mid]["base_text"].strip())
        s.finish_review_edit(False, remember_keep=False)
    check("Sıra boşalınca hazır taslaklar atılır", s.review_queue == [] and s.set_review_queue([]) == [] and s.review_prefetch == {})

    print("\n[8] Tutarlılık bulgusunda madde kimlikleri")
    changed = [
        {"madde_id": M31, "etiket": "Lisans 31", "karar": "ONAYLANDI", "original_text": "a 2,00", "final_text": "a 2,50"},
        {"madde_id": M30, "etiket": "Lisans 30", "karar": "ONAYLANDI", "original_text": "b 2,00", "final_text": "b 2,50"},
    ]

    class StubLLM:
        def generate_structured_output(self, *a: Any, **kw: Any) -> FinalReviewOutput:
            return FinalReviewOutput(
                madde_degerlendirmeleri=[ArticleVerdict(madde_id=M31, ust_norm_uyumu="UYUMLU", gerekce="ok")],
                tutarlilik_bulgulari=[ConsistencyFinding(maddeler=["Lisans 31", M30], aciklama="farklı ifade")],
                genel_degerlendirme="ok",
            )
    fr = run_final_review(changed, {}, s.doc_loader, [], retriever=None, llm_client=StubLLM())
    f0 = (fr.get("tutarlilik_bulgulari") or [{}])[0]
    check("Etiket ve kimlik karışık gelse de kimlikler bulunur", f0.get("madde_idleri") == [M31, M30], str(f0))
    check("Görünen adlar korunur", f0.get("maddeler") == ["Lisans 31", "Lisans 30"], str(f0.get("maddeler")))

    print("\n[9] API uç noktaları (gerçek çalışma alanı, sahte LLM)")
    api_checks()

    passed = sum(1 for _, ok in results if ok)
    print("\n" + "=" * 80)
    print(f"SONUÇ: {passed}/{len(results)} kontrol geçti")
    print("=" * 80)
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
