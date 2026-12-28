"""
Değişiklik akışı için LLM'siz regresyon testi (src/agents/test_degisiklik_akisi.py).

Sürümler ve geri alma, üretilen metnin denetimi, hedef madde bulma, bağlı madde uyum taslakları,
uyum etiketleri, çıktılar ve proje kaydı sınanır.

LLM ajanları sahte (deterministik) sürümlerle değiştirilir; Evren API'ye istek atılmaz.
Çalıştırma:  python -m src.agents.test_degisiklik_akisi
"""

from __future__ import annotations

import os as _ortam

_ortam.environ.setdefault("VARSAYILAN_KUTUPHANE", "odtu")  # sorular ve beklenen maddeler bu kütüphaneye göre yazılmıştır

import os as _os

# Bu test domino davranışını sınar; eş madde aşaması ayrı testte (test_es_madde).
_os.environ.setdefault("MEVZUAT_ES_MADDE", "0")

import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.agents.intent_locator_agent import IntentLocatorAgent
from src.library.profil import belge_bul  # noqa: E402
from src.agents.schemas import (
    AdvisorResponse,
    ConflictLevel,
    DraftOutput,
    HierarchyConflictReport,
    SessionTurnIntentType,
    TurnIntentClassificationResult,
)
from src.agents.session_state import DraftSessionManager
from src.agents.stateful_orchestrator import StatefulMevzuatOrchestrator

TARGET = "madde:odtu_lisans_m35"
YASAK_IFADE = "üç ek sınav"


# ---------------------------------------------------------------------------
# Sahte bileşenler
# ---------------------------------------------------------------------------
class FakeLLM:
    def __init__(self) -> None:
        self.last_call_metrics: Dict[str, Any] = {"llm_latency_ms": 0.0}
        self.next_structured: Any = None

    def generate_structured_output(self, **kwargs: Any) -> Any:
        if self.next_structured is None:
            raise AssertionError("Bu testte LLM çağrılmamalıydı.")
        out, self.next_structured = self.next_structured, None
        return out

    def close(self) -> None:
        pass


class FakeRetriever:
    def retrieve(self, query_text: str, target_madde_id: Any = None, top_n: int = 5, **_: Any) -> List[Dict[str, Any]]:
        return [{"madde_id": TARGET}, {"madde_id": "madde:odtu_lisans_m6"}]

    def similar_upper_norms(self, madde_id: str, **_: Any) -> List[str]:
        return []

    def close(self) -> None:
        pass


class FakeDrafter:
    """Talimatta 'YASAKLI' geçerse yasak ifadeyi içeren metin üretir (halüsinasyon benzetimi)."""

    def __init__(self) -> None:
        self.calls = 0
        self.last_drafter_metrics = {"llm_latency_ms": 0.0}

    def draft_incremental(self, user_instruction: str, current_draft_text: str, **_: Any) -> DraftOutput:
        self.calls += 1
        extra = f" Öğrenciye {YASAK_IFADE} hakkı verilir." if "YASAKLI" in user_instruction else f" [ek {self.calls}]"
        return DraftOutput(
            orijinal_metin=current_draft_text,
            onerilen_metin=current_draft_text + extra,
            degisiklik_gerekcesi="test",
        )


class FakeAuditor:
    """Yalnızca denetlenen METİN yasak ifadeyi içeriyorsa Kırmızı Duvar verir."""

    def __init__(self) -> None:
        self.last_audit_metrics: Dict[str, Any] = {}
        self.text_audits = 0

    @staticmethod
    def _report(blocked: bool) -> HierarchyConflictReport:
        return HierarchyConflictReport(
            is_conflict=blocked,
            conflict_level=ConflictLevel.BLOKLAYICI_KIRMIZI_DUVAR if blocked else ConflictLevel.YOK,
            ihlal_edilen_ust_norm_id="madde:kanun_2547_m44" if blocked else None,
            gerekce="test gerekçesi",
        )

    def audit_turn(self, user_instruction: str, **_: Any) -> HierarchyConflictReport:
        return self._report("üçe çıkar" in user_instruction.lower())

    def audit_proposed_text(self, proposed_text: str, **_: Any) -> HierarchyConflictReport:
        self.text_audits += 1
        return self._report(YASAK_IFADE in proposed_text)


class FakeAdvisor:
    def advise(self, **_: Any) -> AdvisorResponse:
        return AdvisorResponse(durum_ozeti="x", onerilen_alternatifler=["a", "b"], hukuki_tavsiye="y")


def build() -> StatefulMevzuatOrchestrator:
    tmp = Path(tempfile.mkdtemp(prefix="mevzuat_test_"))
    orch = StatefulMevzuatOrchestrator(
        session_manager=DraftSessionManager(exports_dir=tmp),
        llm_client=FakeLLM(),
        retriever=FakeRetriever(),
    )
    orch.drafter_agent = FakeDrafter()
    orch.conflict_auditor = FakeAuditor()
    orch.advisor_agent = FakeAdvisor()
    return orch


def revise(orch: StatefulMevzuatOrchestrator, text: str, undo_and_replace: bool = False) -> Dict[str, Any]:
    """Niyet sınıflandırmasını sabitleyip process_turn çalıştırır."""
    cls = TurnIntentClassificationResult(
        turn_intent=SessionTurnIntentType.AKTIF_TASLAGI_REVIZE_ET,
        target_mevzuat="odtu_lisans",
        target_madde_no="35",
        target_madde_id=TARGET,
        kullanici_talimati_ozeti=text,
        requires_db_retrieval=False,
        confidence_score=1.0,
        undo_steps=1,
        undo_and_replace=undo_and_replace,
    )
    orch.intent_agent.classify_turn = lambda **_: cls  # type: ignore[assignment]
    return orch.process_turn(text)


results: List[tuple] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    results.append((name, cond))
    print(f"  [{'GEÇTİ' if cond else 'KALDI'}] {name}" + (f" — {detail}" if detail and not cond else ""))


# ---------------------------------------------------------------------------
def test_paket_aktif_surum() -> None:
    orch = build()
    s = orch.session
    for i in range(3):
        revise(orch, f"düzenleme {i + 1} ekle")
    v1_text = s.version_stacks[TARGET][1].draft_text
    s.active_version_index[TARGET] = 1  # kullanıcı v3'ten v1'e döndü
    s.record_article_decision("ONAYLANDI")
    pkg = s.package_decisions[TARGET]["proposed_text"]
    check("geri dönülüp onaylanan v1 pakete yazılır", pkg == v1_text)
    check("approved_articles ile paket aynı metni taşır", s.approved_articles[TARGET].draft_text == pkg)


def test_uretilen_metin_denetimi() -> None:
    orch = build()
    revise(orch, "başvuru süresini ekle")
    before = len(orch.session.version_stacks[TARGET])
    res = revise(orch, "masum görünen YASAKLI talimat ekle")
    check("aykırı ÜRETİLEN metin Kırmızı Duvar'a takılır", res["turn_action"] == "RED_WALL_BLOCKED")
    check("aykırı metin sürüm yığınına yazılmaz", len(orch.session.version_stacks[TARGET]) == before)
    check("engel aşaması 'URETILEN_METIN'", res.get("blocked_stage") == "URETILEN_METIN")

    calls_before = orch.drafter_agent.calls
    res2 = revise(orch, "ek sınav hakkını üçe çıkar")
    check("açık ihlalde taslak hiç yazdırılmaz", orch.drafter_agent.calls == calls_before)
    check("engel aşaması 'TALIMAT'", res2.get("blocked_stage") == "TALIMAT")

    ok = revise(orch, "bildirim süresini ekle")
    cur = orch.session.get_current_version(TARGET)
    check("kabul edilen sürüm denetlendi olarak işaretlenir", ok["turn_action"] == "DRAFT_UPDATED" and cur.audited)


def test_kendini_duzeltme() -> None:
    """Kırmızı Duvar'a takılan taslak bir kez düzeltilir; denetim gevşemez."""

    class DuzeltenDrafter(FakeDrafter):
        """İlk yazımda yasak ifadeyi koyar; ihlal bilgisi verilince `mod`a göre davranır."""

        def __init__(self, mod: str) -> None:
            super().__init__()
            self.mod, self.ihlaller = mod, []

        def draft_incremental(self, user_instruction: str, current_draft_text: str, ihlal: Any = None, **kw: Any) -> DraftOutput:
            self.ihlaller.append(ihlal)
            if not ihlal or self.mod == "inat":
                return super().draft_incremental("YASAKLI", current_draft_text)
            if self.mod == "hata":
                raise RuntimeError("yanıt yok")
            out = super().draft_incremental("uygun", current_draft_text)
            if self.mod == "geri_al":
                out.onerilen_metin = current_draft_text
            return out

    def kur(mod: str) -> StatefulMevzuatOrchestrator:
        orch = build()
        orch.drafter_agent = DuzeltenDrafter(mod)
        return orch

    orch = kur("duzelt")
    res = revise(orch, "başvuru süresini ekle")
    d = orch.drafter_agent
    cur = orch.session.get_current_version(TARGET)
    check("düzeltilen taslak yeniden denetlenip kaydedilir",
          res["turn_action"] == "DRAFT_UPDATED" and YASAK_IFADE not in cur.draft_text and cur.audited
          and d.calls == 2 and orch.conflict_auditor.text_audits == 2)
    check("ajana ihlal edilen üst norm, metni, gerekçe ve engellenen metin verilir",
          d.ihlaller[0] is None and bool(d.ihlaller[1]["ust_norm_metni"]) and d.ihlaller[1]["gerekce"] == "test gerekçesi"
          and YASAK_IFADE in d.ihlaller[1]["metin"] and "madde:" not in d.ihlaller[1]["ust_norm"])
    check("düzeltme kullanıcıya bildirilir",
          res["self_correction"]["sonuc"] == "DUZELTILDI" and "bir kez düzeltildi" in res["status_message"])

    orch = kur("inat")
    res = revise(orch, "başvuru süresini ekle")
    check("ikinci metin de aykırıysa engellenir; üçüncü deneme yapılmaz",
          res["turn_action"] == "RED_WALL_BLOCKED" and orch.drafter_agent.calls == 2
          and res["self_correction"]["sonuc"] == "YINE_ENGELLENDI")
    check("engellenen metin kaydedilmez", orch.session.active_version_index.get(TARGET, 0) == 0)
    check("sınır bilgisi üst normun metnini ve takılan talimatı taşır",
          bool(res["limit"]["ust_norm_metni"]) and res["limit"]["talimat"] == "başvuru süresini ekle")

    orch = kur("duzelt")
    orch.conflict_auditor.audit_turn = lambda **_: FakeAuditor._report(True)  # type: ignore[assignment]
    res = revise(orch, "başvuru süresini ekle")
    check("talimatın kendisi aykırıysa başka bir metin uygulanmış gibi sunulmaz",
          res["turn_action"] == "RED_WALL_BLOCKED" and orch.drafter_agent.calls == 1
          and res["self_correction"]["sonuc"] == "TALEP_AYKIRI")

    orch = kur("geri_al")
    res = revise(orch, "başvuru süresini ekle")
    check("düzeltme isteği tümüyle geri aldıysa uygulanmış sayılmaz", res["turn_action"] == "RED_WALL_BLOCKED")

    orch = kur("hata")
    res = revise(orch, "başvuru süresini ekle")
    check("düzeltme çağrısı hata verirse engel sürer",
          res["turn_action"] == "RED_WALL_BLOCKED" and res["self_correction"]["sonuc"] == "DUZELTILEMEDI")

    # Bağlı madde: ikinci denetim yapılamazsa ilk (engelli) rapor geçerlidir
    for mod, beklenen in (("duzelt", "YOK"), ("inat", "BLOKLAYICI_KIRMIZI_DUVAR")):
        orch = kur(mod)
        revise(orch, "başvuru süresini ekle") if mod == "duzelt" else None
        if mod == "inat":
            orch.drafter_agent.mod = "duzelt"
            revise(orch, "başvuru süresini ekle")
            orch.drafter_agent.mod = "inat"
        orch.session.record_article_decision("ONAYLANDI")
        kuyruk = orch.session.cascade_queue
        prep = orch.prepare_cascade_adaptation_inputs(cascade_target_id=kuyruk[0].madde_id)
        once = orch.drafter_agent.calls
        taslak, rapor = orch.run_cascade_draft(prep)
        check(f"bağlı madde taslağı aynı düzeltmeden geçer ({mod})",
              orch.drafter_agent.calls == once + 2 and rapor.conflict_level.value == beklenen)
        orch.finalize_cascade_adaptation(prep, taslak, 0.0, rapor)
        if mod == "inat":
            v = orch.session.get_current_version(kuyruk[0].madde_id)
            check("engelli sürüm denetim tabanı olmaz (aykırılık 'zaten vardı' diye geçmez)",
                  YASAK_IFADE in v.draft_text and YASAK_IFADE not in orch.denetim_tabani(kuyruk[0].madde_id, v))


def test_geri_al_ve_degistir() -> None:
    orch = build()
    revise(orch, "birinci düzenleme ekle")
    revise(orch, "ikinci düzenleme ekle")
    idx_before = orch.session.active_version_index[TARGET]
    res = revise(orch, "geri al ve yerine YASAKLI ifade ekle", undo_and_replace=True)
    check("Kırmızı Duvar'da aktif sürüm değişmez (v2 kalır)",
          res["turn_action"] == "RED_WALL_BLOCKED" and orch.session.active_version_index[TARGET] == idx_before)
    res_ok = revise(orch, "geri al ve yerine uygun ifade ekle", undo_and_replace=True)
    stack = orch.session.version_stacks[TARGET]
    check("başarılı değiştirmede v2 atılır, yeni metin v1 üzerine kurulur",
          res_ok["turn_action"] == "DRAFT_UPDATED" and len(stack) == 3 and stack[2].draft_text.startswith(stack[1].draft_text))


def test_hedef_belirsizligi() -> None:
    orch = build()
    cls = TurnIntentClassificationResult(
        turn_intent=SessionTurnIntentType.YENI_MADDE_AC_VE_DUZENLE,
        target_mevzuat=None, target_madde_no=None, target_madde_id=None,
        kullanici_talimati_ozeti="süreyi uzat", requires_db_retrieval=True, confidence_score=0.3,
    )
    orch.intent_agent.classify_turn = lambda **_: cls  # type: ignore[assignment]
    prep = orch.prepare_turn_target("süreyi uzat")
    check("hedef yoksa prepare hiçbir madde açmaz", prep["target_madde_id"] is None and orch.session.active_madde_id is None)
    res = orch.process_turn("süreyi uzat")
    check("hedef yoksa kullanıcıya madde sorulur", res["turn_action"] == "TARGET_NEEDED")
    check("aday maddeler önerilir", len(res.get("target_candidates") or []) >= 1)
    check("hiçbir madde değiştirilmez", not orch.session.version_stacks)

    # LLM uydurma kimlik üretirse None'a çekilir
    agent = IntentLocatorAgent(llm_client=FakeLLM(), retriever=FakeRetriever())
    agent.llm_client.next_structured = TurnIntentClassificationResult(
        turn_intent=SessionTurnIntentType.YENI_MADDE_AC_VE_DUZENLE,
        target_mevzuat="odtu_lisans", target_madde_no="999", target_madde_id="madde:odtu_lisans_m999",
        kullanici_talimati_ozeti="x", requires_db_retrieval=True, confidence_score=0.9,
    )
    out = agent.classify_turn("lisans yönetmeliğinde bir şeyi değiştirmek istiyorum")
    check("külliyatta olmayan kimlik None'a çekilir", out.target_madde_id is None, str(out.target_madde_id))


def test_hizli_kurallar() -> None:
    agent = IntentLocatorAgent(llm_client=FakeLLM(), retriever=FakeRetriever())
    r = agent._fast_rule_classify_turn("kayıt dondurma talebini geri alma hakkı ekle", TARGET)
    check("'geri alma hakkı' hızlı kuralda geri al sayılmaz",
          r is None or r.turn_intent != SessionTurnIntentType.GERI_AL_UNDO)
    r = agent._fast_rule_classify_turn("geri al", TARGET)
    check("düz 'geri al' hâlâ hızlı geri almadır", r is not None and r.turn_intent == SessionTurnIntentType.GERI_AL_UNDO)
    r = agent._fast_rule_classify_turn("bu maddenin etkisini açıkla", TARGET)
    check("açıklama isteği taslağı değiştirmez (LLM'e devredilir)", r is None)
    r = agent._fast_rule_classify_turn("başvuru süresini 30 güne çıkar", TARGET)
    check("açık düzenleme komutu hızlı yoldan gider",
          r is not None and r.turn_intent == SessionTurnIntentType.AKTIF_TASLAGI_REVIZE_ET)
    doc = lambda metin: belge_bul(agent.corpus, metin)  # noqa: E731
    check("metinde ilk geçen belge adı seçilir (sonradan geçen 'başarı sıralaması' hedefi değiştirmez)",
          doc("çift ana dal yönergesi 7. maddenin 7. fıkrasını (dgs ile yerleşenlerin başarı sıralaması şartlı programlara başvurusu) kaldıralım") == "odtu_cift_anadal"
          and doc("lisans yönetmeliği 20. maddeye, ders sayımı başvurularının elektronik ortamda yapılacağını ekleyelim") == "odtu_lisans")
    check("aynı yerde başlayan adlarda uzun/özel olan önceliklidir",
          doc("yök 7143 uygulama ilkeleri 3. madde") == "yok_7143" and doc("yök lisansüstü eğitim yönetmeliği 9. madde") == "yok_lisansustu")


def test_uyum_taslagi_denetimi() -> None:
    orch = build()
    revise(orch, "ana madde düzenlemesi ekle")
    orch.session.record_article_decision("ONAYLANDI")
    queue = orch.session.cascade_queue
    if not queue:
        check("(atlandı) ana maddenin bağlı maddesi yok", True)
        return
    sub_id = queue[0].madde_id
    prep = orch.prepare_cascade_adaptation_inputs(cascade_target_id=sub_id, switch_active=True)
    prep["cascade_instruction"] += " YASAKLI"
    draft = orch.drafter_agent.draft_incremental(user_instruction=prep["cascade_instruction"], current_draft_text=prep["orig_text"])
    report = orch.audit_cascade_draft(prep, draft)
    res = orch.finalize_cascade_adaptation(prep, draft, 0.0, conflict_report=report)
    check("intibak taslağı denetlenir ve Kırmızı Duvar işaretlenir",
          orch.session.get_current_version(sub_id).conflict_level == "BLOKLAYICI_KIRMIZI_DUVAR"
          and "Kırmızı Duvar" in res["status_message"])
    try:
        orch.session.record_article_decision("ONAYLANDI")
        check("Kırmızı Duvar'lı intibak taslağı onaylanamaz", False)
    except ValueError:
        check("Kırmızı Duvar'lı intibak taslağı onaylanamaz", True)


def test_uyum_etiketleri() -> None:
    orch = build()
    revise(orch, "denetimli düzenleme ekle")  # açık, onaylanmamış taslak
    rep = orch.run_full_legislation_check()
    check("açık taslak 'kabul edildi' sayılmaz", rep["approved_changes_count"] == 0 and rep["open_draft_count"] == 1)
    item = rep["comparison_items"][0]
    check("denetlenmiş metin gerçek denetim sonucuyla etiketlenir", item["uyum_kodu"] == "UYUMLU")
    labels = {u["uyum_kodu"] for u in rep["upper_norm_relations"]}
    check("üst norm ilişkileri sabit etiket taşımaz", labels <= {"UYUMLU"} and all("uyum_kodu" in u for u in rep["upper_norm_relations"]))

    # denetlenmemiş sürüm (eski kayıtlardan gelen) "DENETLENMEDİ" görünür ve Senato metni ihlal yok demez
    orch.session.apply_edit(user_instruction="eski kayıt", new_draft_text="eski kayıttan gelen metin")
    rep2 = orch.run_full_legislation_check()
    check("denetlenmemiş metin 'DENETLENMEDİ' etiketi alır", rep2["comparison_items"][0]["uyum_kodu"] == "DENETLENMEDI")
    gerekce = rep2["senate_summary"]["genel_gerekce"]
    check("Senato metni denetlenmemiş değişiklikte 'aşan husus yok' demez",
          "tespit edilmemiştir" not in gerekce and "inceleme gerekmektedir" in gerekce)


def test_ana_madde_ve_ciktilar() -> None:
    from src.agents.llm_client import EvrenLLMClient
    from src.utils.diff_engine import generate_split_diff_html
    from src.utils.export_paths import save_with_fallback
    import threading

    orch = build()
    orch.session.open_article("madde:odtu_lisans_m6")  # yalnızca göz atma
    check("göz atılan madde ana madde olmaz", orch.session.primary_madde_id is None)
    revise(orch, "ilk düzenleme ekle")
    check("ilk düzenlenen madde ana madde olur", orch.session.primary_madde_id == TARGET)

    llm = EvrenLLMClient()
    llm.last_call_metrics = {"llm_latency_ms": 1.0}
    seen: List[Any] = []
    t = threading.Thread(target=lambda: seen.append(llm.last_call_metrics))
    t.start(); t.join()
    llm.close()
    check("LLM metrikleri iş parçacıkları arasında paylaşılmaz", seen == [{}])

    tmp = Path(tempfile.mkdtemp(prefix="mevzuat_lock_"))
    target = tmp / "paket.docx"
    calls: List[str] = []

    def locked_save(path: str) -> None:
        calls.append(path)
        if path == str(target):
            raise PermissionError("Word'de açık")
        Path(path).write_text("x", encoding="utf-8")

    saved = save_with_fallback(locked_save, target)
    check("kilitli dosyada kayıt düşmez, yeni adla yazılır", saved != target and saved.exists())
    s = orch.session
    check("dosya adları çalışma etiketini taşır",
          s.export_tag in s.export_filename("degisiklik_paketi", ".docx"))

    r = generate_split_diff_html("(1) A metni.\n(2) B metni.", "(1) A metni.\n(2) B yeni metni.")
    check("fıkra sonları karşılaştırmada korunur", "<br>" in r["left_html"] and "<br>" in r["right_html"])


def test_pdf_ciktilari() -> None:
    """30.11: PDF'ler madde verisinden reportlab ile dizilir (güncel metin + karşılaştırma cetveli)."""
    import pymupdf as fitz

    orch = build()
    s = orch.session
    revise(orch, "pdf denemesi ekle")
    s.record_article_decision("ONAYLANDI")
    exports = s.modified_document_exports
    early = exports[0]["updated_pdf_filename"] if exports else None
    check("onayda dosya yazılmaz, adlar hemen bilinir (çıktı indirmede üretilir)",
          s.exports_dirty and bool(early) and not (s.exports_dir / early).exists())
    s.ensure_exports()
    exports = s.modified_document_exports
    check("ensure_exports sonrası çıktılar güncel", not s.exports_dirty)
    pdf_name = exports[0]["updated_pdf_filename"] if exports else None
    check("PDF: onay sonrası güncel metin PDF'i üretilir", bool(pdf_name) and (s.exports_dir / pdf_name).exists())
    if pdf_name:
        text = "".join(pg.get_text() for pg in fitz.open(s.exports_dir / pdf_name))
        proposed = s.package_decisions[TARGET]["proposed_text"]
        check("PDF: onaylanan metin ve 'Değişik: Taslak' notu PDF'te yer alır",
              proposed.split()[-1].strip(".") in text and "Değişik: Taslak" in text and "TASLAKTIR" in text)
        check("PDF: Türkçe karakterler metin olarak okunur", "Değişik" in text and "ı" in text)
    cetvel = s.comparison_pdf_path
    check("PDF: karşılaştırma cetveli üretilir", bool(cetvel) and Path(cetvel).exists())
    if cetvel:
        ctext = "".join(pg.get_text() for pg in fitz.open(cetvel))
        check("PDF: cetvelde Mevcut / Önerilen / Gerekçe sütunları var",
              all(h in ctext for h in ("Mevcut Metin", "Önerilen Metin", "Gerekçe")))
    rep = orch.run_full_legislation_check()
    check("PDF: son kontrol raporu cetvel dosyasını verir", bool(rep.get("comparison_pdf_filename")))


def test_domino_komutu_ve_kayit() -> None:
    """Domino komutu, kilitli madde, ana madde reddi, proje açılışı ve rapor boyutu."""
    from src.agents.session_state import DraftSessionManager as _DSM
    from src.retrieval.hybrid_retriever import HybridRetriever

    # 1) "Etkilenen maddeleri de düzelt" komutu kuyruğu silmez, onay düğmesiyle aynı işi yapar
    p_id = "madde:odtu_lisans_m10"
    orch = build()
    orch._ensure_article_and_context_loaded(target_madde_id=p_id, search_query=p_id)  # noqa: SLF001
    orch.session.apply_edit_for_article(p_id, "test", orch.session.get_original_version(p_id).draft_text + " [x]")
    cls = TurnIntentClassificationResult(
        turn_intent=SessionTurnIntentType.DOMINO_ETKILENENLERE_GEC, target_mevzuat="odtu_lisans",
        target_madde_no="10", target_madde_id=p_id, kullanici_talimati_ozeti="domino",
        requires_db_retrieval=False, confidence_score=1.0,
    )
    orch.intent_agent.classify_turn = lambda **_: cls
    res = orch.process_turn("Tamam beğendim, etkilenen maddeleri de düzelt")
    s = orch.session
    dep_ids = [q.madde_id for q in s.cascade_queue]
    check("domino komutu ana maddeyi onaylar", s.primary_approved and res["turn_action"] in ("PRIMARY_APPROVED", "ALL_COMPLETED"))
    check("domino komutu bağlı madde kuyruğunu silmez", "madde:odtu_cift_anadal_m7" in dep_ids)
    check("bağlı madde incelenmeden 'onaylandı' sayılmaz",
          "madde:odtu_cift_anadal_m7" not in s.approved_articles and not s.is_all_cascade_completed())
    res2 = orch.process_turn("Tamam beğendim, etkilenen maddeleri de düzelt")
    check("ikinci domino komutu yalnızca bilgi verir", res2["turn_action"] == "INFO_RESPONSE" and len(s.cascade_queue) == len(dep_ids))

    # 2) Kilitli (Kanun / YÖK) madde elle de değiştirilemez
    orch2 = build()
    orch2.session.open_article("madde:kanun_2547_m44")
    try:
        orch2.apply_manual_edit("Değiştirilmiş metin", "")
        locked_ok = False
    except ValueError:
        locked_ok = True
    check("kilitli madde elle düzenlenemez", locked_ok and len(orch2.session.version_stacks["madde:kanun_2547_m44"]) == 1)

    # 3) Ana madde için 'orijinal hâlini koru' yok; çalışma bozulmaz
    orch3 = build()
    revise(orch3, "ana madde reddi denemesi")
    try:
        orch3.session.record_article_decision("ONAYLANMADI")
        rej = False
    except ValueError:
        rej = True
    check("ana madde reddi istenirse çalışma silinmez", rej and len(orch3.session.version_stacks[TARGET]) == 2)

    # 4) Proje açılışı çıktıları baştan üretmez; çıktılar güncelse tekrar yazılmaz
    orch3.session.record_article_decision("ONAYLANDI")
    orch3.session.ensure_exports()
    snap = orch3.session.export_session_snapshot()
    s4 = _DSM(exports_dir=orch3.session.exports_dir)
    s4.load_session_snapshot(snap)
    check("güncel çıktılı proje açılınca dosyalar yeniden üretilmez", not s4.exports_dirty)
    snap["exports_dirty"] = True
    s5 = _DSM(exports_dir=orch3.session.exports_dir)
    s5.load_session_snapshot(snap)
    check("güncel olmayan çıktılar indirmede üretilmek üzere işaretlenir", s5.exports_dirty)

    # 5) Son kontrol raporu yalnızca değişen maddeleri tutar (belge iki kez saklanmaz)
    rep = orch3.run_full_legislation_check()
    docs = rep["modified_documents_preview"]
    check("raporda belge maddeleri tekrar saklanmaz",
          docs and all("articles" not in d and all(m.get("is_modified") for m in d["maddeler"]) for d in docs))
    rep2 = orch3.run_full_legislation_check(reuse_final_review=True)
    check("geçici madde onayında önceki son inceleme kullanılır", rep2["final_review"] is rep["final_review"])

    # 6) Arama motoru ölçümleri iş parçacığına özel; sıralamada yayma kararı parametreyle verilir
    import threading
    r = HybridRetriever.__new__(HybridRetriever)
    r._metrics_local = threading.local()
    r.last_metrics = {"target_madde_id": "x"}
    seen: List[Any] = []
    t = threading.Thread(target=lambda: seen.append(dict(r.last_metrics)))
    t.start(); t.join()
    check("arama ölçümleri kullanıcılar (iş parçacıkları) arasında paylaşılmaz", seen == [{}])


def test_hedef_adaylari() -> None:
    """Belge/madde seçilmeden yazılan komutta hedef, arama adaylarından seçilir."""
    M24, M34, KILITLI = "madde:odtu_lisans_m24", "madde:odtu_lisans_m34", "madde:kanun_2547_m44"

    class RecLLM(FakeLLM):
        def __init__(self) -> None:
            super().__init__()
            self.kwargs: Dict[str, Any] = {}

        def generate_structured_output(self, **kwargs: Any) -> Any:
            self.kwargs = kwargs
            return super().generate_structured_output(**kwargs)

    def cls_for(target: Any) -> TurnIntentClassificationResult:
        return TurnIntentClassificationResult(
            turn_intent=SessionTurnIntentType.YENI_MADDE_AC_VE_DUZENLE,
            target_mevzuat=None, target_madde_no=None, target_madde_id=target,
            kullanici_talimati_ozeti="x", requires_db_retrieval=True, confidence_score=0.8,
        )

    cands = [
        {"madde_id": M24, "mevzuat_adi": "Lisans", "madde_no": "Madde 24", "madde_basligi": "Dersten çekilme",
         "degistirilemez": False, "ozet": "Dersten çekilme işlemi onuncu hafta içinde yapılır"},
        {"madde_id": KILITLI, "mevzuat_adi": "2547", "madde_no": "Madde 44", "madde_basligi": "Öğrenim süresi",
         "degistirilemez": True, "ozet": "..."},
    ]
    msg = "dersten çekilme süresini onuncu haftanın sonuna kadar uzat"

    agent = IntentLocatorAgent(llm_client=RecLLM(), retriever=FakeRetriever())
    agent.llm_client.next_structured = cls_for(M24)
    out = agent.classify_turn(msg, candidate_provider=lambda: cands)
    check("Hedef: listedeki aday seçilirse kabul edilir", out.target_madde_id == M24, str(out.target_madde_id))
    up = agent.llm_client.kwargs.get("user_prompt", "")
    check("Hedef: adaylar prompt'a yazılır", M24 in up and "ARAMA İLE BULUNAN ADAY" in up)
    check("Hedef: kilitli aday prompt'ta işaretlenir", "hedef seçilemez" in up)
    check("Hedef: sınıflandırma düşünmesiz çalışır", agent.llm_client.kwargs.get("thinking") is False)

    agent.llm_client.next_structured = cls_for(M34)
    out = agent.classify_turn(msg, candidate_provider=lambda: cands)
    check("Hedef: liste dışı tahmin reddedilir (yanlış madde sessizce düzenlenmez)", out.target_madde_id is None, str(out.target_madde_id))

    agent.llm_client.next_structured = cls_for(KILITLI)
    out = agent.classify_turn(msg, candidate_provider=lambda: cands)
    check("Hedef: kilitli aday hedef olamaz", out.target_madde_id is None, str(out.target_madde_id))

    agent.llm_client.next_structured = cls_for(M34)
    out = agent.classify_turn("34. maddede çekilme süresini uzat", candidate_provider=lambda: cands)
    check("Hedef: açık madde numarası liste dışında da geçerlidir", out.target_madde_id == M34, str(out.target_madde_id))

    called: List[int] = []
    out = agent.classify_turn("lisans yönetmeliği madde 24 çekilme süresini uzat",
                              candidate_provider=lambda: called.append(1) or cands)
    check("Hedef: belge + madde no yazılınca arama yapılmaz (hızlı yol)", out.target_madde_id == M24 and not called,
          f"{out.target_madde_id} {called}")

    # Orkestratör: arama yalnızca aktif madde ve seçili belge yokken yapılır; "hangi madde?" yanıtı aramayı tekrarlamaz
    class CountRetriever(FakeRetriever):
        n = 0

        def retrieve(self, query_text: str, target_madde_id: Any = None, top_n: int = 5, **_: Any) -> List[Dict[str, Any]]:
            CountRetriever.n += 1
            return [{"madde_id": M24}, {"madde_id": KILITLI}, {"madde_id": M34}]

    orch = build()
    orch.retriever = CountRetriever()
    seen: Dict[str, Any] = {}

    def fake_classify(**kw: Any) -> TurnIntentClassificationResult:
        prov = kw.get("candidate_provider")
        seen["provider"] = prov
        seen["cands"] = prov() if prov else None
        return cls_for(None)

    orch.intent_agent.classify_turn = fake_classify  # type: ignore[assignment]
    orch.prepare_turn_target(msg)
    check("Hedef: belge seçili değilken aday arama yapılır",
          bool(seen["cands"]) and seen["cands"][0]["madde_id"] == M24 and "ozet" in seen["cands"][0])
    res = orch.process_turn(msg)
    names = [c["madde_id"] for c in res.get("target_candidates") or []]
    check("Hedef: 'hangi madde?' yanıtı önbellekteki adayları kullanır (tek arama)", CountRetriever.n == 1, str(CountRetriever.n))
    check("Hedef: önerilerde düzenlenebilir maddeler önce gelir", names[:2] == [M24, M34], str(names))

    orch2 = build()
    orch2.retriever = CountRetriever()
    orch2.intent_agent.classify_turn = fake_classify  # type: ignore[assignment]
    orch2.session.select_document("mevzuat:odtu_lisans_yonetmeligi")
    orch2.prepare_turn_target(msg)
    check("Hedef: belge seçiliyken aday araması yapılmaz (belgenin madde listesi yeterli)", seen["provider"] is None)


def main() -> None:
    print("=" * 80)
    print("DEĞİŞİKLİK AKIŞI — LLM'SİZ REGRESYON TESTİ")
    print("=" * 80)
    for fn in (test_paket_aktif_surum, test_uretilen_metin_denetimi, test_kendini_duzeltme, test_geri_al_ve_degistir, test_hedef_belirsizligi, test_hizli_kurallar, test_uyum_taslagi_denetimi, test_uyum_etiketleri, test_ana_madde_ve_ciktilar, test_pdf_ciktilari, test_domino_komutu_ve_kayit, test_hedef_adaylari):
        print(f"\n{fn.__name__}")
        fn()
    failed = [n for n, ok in results if not ok]
    print("\n" + "-" * 80)
    print(f"{len(results) - len(failed)}/{len(results)} kontrol geçti.")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
