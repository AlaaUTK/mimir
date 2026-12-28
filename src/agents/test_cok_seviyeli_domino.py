"""
Çok seviyeli domino ve hızlı ön eleme (triage) için LLM'siz test
(src/agents/test_cok_seviyeli_domino.py).

Gerçek külliyat ve atıf grafiği kullanılır; LLM ajanları sahte sürümlerle değiştirilir.
Örnek zincir: ODTÜ Lisans m.10 → ÇAP m.7 → ÇAP Geçici m.1, Geçici m.2, m.19.
Çalıştırma:  python -m src.agents.test_cok_seviyeli_domino
"""

from __future__ import annotations

import os as _ortam

_ortam.environ.setdefault("VARSAYILAN_KUTUPHANE", "odtu")  # sorular ve beklenen maddeler bu kütüphaneye göre yazılmıştır

import os as _os

# Bu test domino davranışını sınar; eş madde aşaması ayrı testte (test_es_madde).
_os.environ.setdefault("MEVZUAT_ES_MADDE", "0")

import sys
from pathlib import Path
from typing import Any, Dict, List

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.projects import build_overview
from src.agents import session_state
from src.agents.cascade_triage_agent import CascadeTriageAgent, TriageDecision, TriageOutput, kayan_atif
from src.agents.session_state import CascadeQueueItem, DraftSessionManager
from src.agents.test_degisiklik_akisi import build

LISANS_M10 = "madde:odtu_lisans_m10"
CAP_M7 = "madde:odtu_cift_anadal_m7"
CAP_GM1 = "madde:odtu_cift_anadal_gm1"
CAP_GM2 = "madde:odtu_cift_anadal_gm2"
CAP_M19 = "madde:odtu_cift_anadal_m19"
LISANS_M28 = "madde:odtu_lisans_m28"
LISANS_GM2 = "madde:odtu_lisans_gm2"

results: List[tuple] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    results.append((name, cond))
    print(f"  [{'GEÇTİ' if cond else 'KALDI'}] {name}" + (f" — {detail}" if detail and not cond else ""))


def ids(orch: Any) -> List[str]:
    return [q.madde_id for q in orch.session.cascade_queue]


def start(primary: str) -> Any:
    """Ana maddeyi açar, metnini değiştirir ve onaylar (bağlı maddeler kuyruğu kurulur)."""
    orch = build()
    orch._ensure_article_and_context_loaded(target_madde_id=primary, search_query=primary)  # noqa: SLF001
    orig = orch.session.get_original_version(primary).draft_text
    orch.session.apply_edit_for_article(primary, "test", orig + " [ana madde değişti]")
    orch.session.record_article_decision("ONAYLANDI")
    return orch


def approve_changed(orch: Any, madde_id: str) -> Dict[str, Any]:
    s = orch.session
    if s.active_madde_id != madde_id:
        s.open_article(madde_id, neighbor_count=2)
    orig = s.get_original_version(madde_id).draft_text
    s.apply_edit_for_article(madde_id, "uyum", orig + " [uyumlandı]")
    return s.record_article_decision("ONAYLANDI")


# ---------------------------------------------------------------------------
def test_zincir() -> None:
    orch = start(LISANS_M10)
    s = orch.session
    check("1. seviye: Lisans m.10 onayında yalnızca ÇAP m.7 kuyrukta", ids(orch) == [CAP_M7], str(ids(orch)))
    check("1. seviye kaydı depth=1, ebeveyni ana madde",
          s.cascade_queue[0].depth == 1 and s.cascade_queue[0].parent_madde_id == LISANS_M10)

    res = approve_changed(orch, CAP_M7)
    q = s.cascade_queue
    check("ÇAP m.7 değiştirilerek onaylanınca 3 alt madde eklenir",
          set(ids(orch)) == {CAP_M7, CAP_GM1, CAP_GM2, CAP_M19} and len(q) == 4, str(ids(orch)))
    check("Alt maddeler ebeveynin hemen arkasında, depth=2, ebeveyn=ÇAP m.7",
          ids(orch)[0] == CAP_M7 and all(i.depth == 2 and i.parent_madde_id == CAP_M7 for i in q[1:]))
    check("Sıra numaraları yeniden verilir", [i.order for i in q] == [1, 2, 3, 4])
    check("Karar sonucu: iş bitmedi ve eklenen maddeler mesajda",
          not res["all_completed"] and "3 madde daha listeye eklendi" in res["message"], res["message"])
    check("Sıradaki (2. seviye) madde otomatik açılır", s.active_madde_id == q[1].madde_id)
    check("Zincir: alt madde → ÇAP m.7 → Lisans m.10", s.chain_to_primary(CAP_GM1) == [CAP_M7, LISANS_M10])

    # Ön eleme girdileri: ebeveyn, ana madde değil onaylanmış ÇAP m.7
    prep = orch.prepare_triage_inputs()
    check("Ön eleme girdisi: 3 madde, ebeveyni ÇAP m.7",
          sorted(i["madde_id"] for i in prep["items"]) == sorted([CAP_GM1, CAP_GM2, CAP_M19])
          and all(i["parent_id"] == CAP_M7 for i in prep["items"]))
    p = prep["parents"][CAP_M7]
    check("Ön eleme girdisi: ebeveynin eski ve yeni metni farklı", p["eski"] != p["yeni"] and "[uyumlandı]" in p["yeni"])

    # 2. seviye uyum taslağı ebeveyne (ÇAP m.7) göre hazırlanır, zincir bağlamda
    adapt = orch.prepare_cascade_adaptation_inputs(cascade_target_id=CAP_GM2)
    ctx = {c["madde_id"]: c.get("tam_metin", "") for c in adapt["ctx_bundle"]["context_articles"]}
    check("2. seviye taslak: ebeveyn ÇAP m.7, zincir [ÇAP m.7, Lisans m.10]",
          adapt["parent_id"] == CAP_M7 and adapt["chain"] == [CAP_M7, LISANS_M10])
    check("2. seviye taslak: talimatta değişiklik zinciri yazılı", "Değişiklik zinciri" in adapt["cascade_instruction"])
    check("2. seviye taslak: bağlamda ebeveyn ve ana maddenin YENİ metinleri",
          "[uyumlandı]" in ctx.get(CAP_M7, "") and "[ana madde değişti]" in ctx.get(LISANS_M10, ""))

    # Kayıt / geri yükleme yeni alanları korur
    snap = s.export_session_snapshot()
    s2 = DraftSessionManager(exports_dir=s.exports_dir)
    s2.load_session_snapshot(snap)
    check("Kayıt/yükleme: seviye ve ebeveyn bilgisi korunur",
          [(i.madde_id, i.depth, i.parent_madde_id) for i in s2.cascade_queue]
          == [(i.madde_id, i.depth, i.parent_madde_id) for i in q])
    old = CascadeQueueItem(**{k: v for k, v in q[0].model_dump().items() if k not in ("depth", "triage", "triage_gerekce", "otomatik_karar")})
    check("Eski kayıt (yeni alanlar yok) varsayılanlarla yüklenir", old.depth == 1 and old.triage is None and not old.otomatik_karar)


def test_budama() -> None:
    orch = start(LISANS_M10)
    s = orch.session
    s.record_article_decision("ONAYLANMADI")  # ÇAP m.7 orijinal korundu
    check("Orijinali korunan maddenin alt maddeleri eklenmez", ids(orch) == [CAP_M7])
    check("Zincir koptuğunda iş biter", s.is_all_cascade_completed())

    orch = start(LISANS_M10)
    s = orch.session
    s.record_article_decision("ONAYLANDI")  # metin değişmeden onay
    check("Metin değişmeden onaylanan maddenin alt maddeleri eklenmez", ids(orch) == [CAP_M7])

    orch = start(LISANS_M10)
    s = orch.session
    approve_changed(orch, CAP_M7)
    s.record_article_decision("ONAYLANMADI")  # açık olan ilk alt madde için karar
    decided_child = s.cascade_queue[1].madde_id
    s.open_article(CAP_M7, neighbor_count=2)
    s.record_article_decision("ONAYLANMADI")  # ÇAP m.7 kararı geri çevrildi
    check("Ebeveyn kararı 'orijinal korundu'ya dönerse kararsız alt maddeler çıkar, karar verilen kalır",
          ids(orch) == [CAP_M7, decided_child], str(ids(orch)))
    check("Budama sonrası aktif sıra geçerli", -1 <= s.cascade_active_pos < len(s.cascade_queue))


def test_ziyaret_ve_derinlik() -> None:
    orch = start(LISANS_M10)
    s = orch.session
    graph = s.doc_loader.graph
    real_index = graph.dependents
    try:
        graph.dependents = {
            CAP_M7: [
                {"madde_id": LISANS_M10, "iliski_tipi": "DAYANAK_ALIR"},       # ana madde: döngü
                {"madde_id": "madde:kanun_2547_m44", "iliski_tipi": "DAYANAK_ALIR"},  # değiştirilemez
                {"madde_id": CAP_GM1, "iliski_tipi": "SURE_VEYA_SAYI_BAGLAR"},
            ],
            CAP_GM1: [{"madde_id": CAP_M7, "iliski_tipi": "DAYANAK_ALIR"},  # geri dönüş: döngü
                      {"madde_id": CAP_GM2, "iliski_tipi": "DAYANAK_ALIR"}],
            CAP_GM2: [{"madde_id": CAP_M19, "iliski_tipi": "DAYANAK_ALIR"}],
        }
        added = s.extend_cascade_with_dependents(CAP_M7)
        check("Ana madde ve değiştirilemez madde tekrar/hiç eklenmez", [a.madde_id for a in added] == [CAP_GM1])
        added = s.extend_cascade_with_dependents(CAP_GM1)
        check("Ziyaret edilmiş madde (ÇAP m.7) eklenmez; 3. seviye eklenir",
              [a.madde_id for a in added] == [CAP_GM2] and added[0].depth == 3)
        added = s.extend_cascade_with_dependents(CAP_GM2)
        check(f"Derinlik sınırı ({session_state.MAX_CASCADE_DEPTH}) aşılmaz", added == [])
        added = s.extend_cascade_with_dependents(CAP_M7)
        check("Aynı madde ikinci kez genişletilince yinelenen kayıt oluşmaz", added == [] and len(set(ids(orch))) == len(ids(orch)))
    finally:
        graph.dependents = real_index


def test_on_eleme_sonuclari() -> None:
    orch = start(LISANS_M10)
    s = orch.session
    approve_changed(orch, CAP_M7)
    active_before = s.active_madde_id
    applied = s.apply_triage_results({
        CAP_GM1: {"gerekli": False, "gerekce": "Geçici madde ilgisiz."},
        CAP_GM2: {"gerekli": True, "gerekce": "Süreye atıf var."},
        CAP_M19: {"gerekli": False, "gerekce": "Usul maddesi etkilenmiyor."},
        CAP_M7: {"gerekli": False, "gerekce": "karar verilmiş madde"},
    })
    item = {q.madde_id: q for q in s.cascade_queue}
    check("Gereksiz bulunanların orijinali otomatik korunur",
          sorted(applied["auto_kept"]) == sorted([CAP_GM1, CAP_M19])
          and all(item[m].status == "ONAYLANMADI" and item[m].otomatik_karar for m in (CAP_GM1, CAP_M19)))
    check("Otomatik kararlar pakete gerekçesiyle yazılır",
          s.package_decisions[CAP_GM1].get("otomatik") is True
          and s.package_decisions[CAP_GM1]["rationale"] == "Geçici madde ilgisiz.")
    check("Gerekli bulunan madde karar bekler", item[CAP_GM2].triage == "GEREKLI" and item[CAP_GM2].status != "ONAYLANMADI")
    check("Karar verilmiş maddeye ön eleme sonucu yazılmaz", item[CAP_M7].status == "ONAYLANDI" and item[CAP_M7].triage is None)
    check("Açık madde otomatik korunduysa sıradaki gerekli madde açılır",
          active_before in applied["auto_kept"] and s.active_madde_id == CAP_GM2)
    check("Ön eleme sonrası bekleyen ön eleme kalmaz", orch.prepare_triage_inputs()["items"] == [])

    reopened = s.reopen_auto_kept(CAP_GM1)
    check("'Yine de uyum taslağı hazırla': karar kalkar, madde açılır",
          reopened is not None and CAP_GM1 not in s.package_decisions and s.active_madde_id == CAP_GM1
          and item[CAP_GM1].status == "DUZENLENIYOR" and not item[CAP_GM1].otomatik_karar and item[CAP_GM1].triage == "GEREKLI")

    ov = build_overview(s.export_session_snapshot())
    check("Proje özeti otomatik korunanı 'aynen kaldı' sayar", ov["linked_total"] == 4 and ov["linked_rejected"] == 1, str(ov))

    # Tek bağlı maddesi gereksiz bulunan projede iş doğrudan biter (Lisans m.28 → Geçici m.2)
    orch = start(LISANS_M28)
    s = orch.session
    check("Lisans m.28: kuyrukta yalnız Geçici m.2", ids(orch) == [LISANS_GM2], str(ids(orch)))
    s.apply_triage_results({LISANS_GM2: {"gerekli": False, "gerekce": "ilgisiz"}})
    check("Tek madde gereksizse tüm kararlar verilmiş olur", s.is_all_cascade_completed())


class ScriptedLLM:
    def __init__(self, out: Any = None, fail: bool = False) -> None:
        self.out, self.fail, self.calls = out, fail, []

    def generate_structured_output(self, *args: Any, **kwargs: Any) -> Any:
        self.calls.append((args, kwargs))
        if self.fail:
            raise RuntimeError("servis yok")
        return self.out


def test_on_eleme_ajani() -> None:
    parents = {"P": {"etiket": "Üst", "eski": "Öğrenci en geç iki yarıyıl içinde başvurur.", "yeni": "Öğrenci en geç üç yarıyıl içinde başvurur."}}
    items = [
        {"madde_id": "A", "parent_id": "P", "etiket": "A", "iliski_tipi": "SURE_VEYA_SAYI_BAGLAR", "metin": "İki yarıyıl süresi dolan öğrenci kaydı silinir."},
        {"madde_id": "B", "parent_id": "P", "etiket": "B", "iliski_tipi": "DAYANAK_ALIR", "metin": "Bu esaslar Senato kararıyla yürürlüğe girer."},
        {"madde_id": "C", "parent_id": "P", "etiket": "C", "iliski_tipi": "DAYANAK_ALIR", "metin": "Diğer hükümler."},
    ]
    llm = ScriptedLLM(TriageOutput(kararlar=[
        TriageDecision(madde_id="A", degisiklik_gerekli=False, gerekce="model yanıldı"),
        TriageDecision(madde_id=" B ", degisiklik_gerekli=False, gerekce="genel dayanak"),
    ]))
    agent = CascadeTriageAgent(llm_client=llm)  # type: ignore[arg-type]
    res = agent.triage(parents, items)
    check("Tek LLM çağrısı, düşünmesiz", len(llm.calls) == 1 and llm.calls[0][1].get("thinking") is False)
    check("Kural: değişen süre ('iki yarıyıl') alt maddede geçiyorsa 'gerekli'ye çevrilir",
          res["A"]["gerekli"] and res["A"]["kaynak"] == "kural")
    check("Model 'gereksiz' dediyse ve kural tetiklenmediyse gereksiz kalır", not res["B"]["gerekli"] and res["B"]["kaynak"] == "llm")
    check("Modelin atladığı madde 'gerekli' sayılır", res["C"]["gerekli"] and res["C"]["kaynak"] == "varsayilan")
    prompt = agent.build_prompt(parents, items)
    check("İstemde eski/yeni metin ve bütün maddeler var",
          "iki yarıyıl" in prompt and "üç yarıyıl" in prompt and all(f"madde_id: {i}" in prompt for i in "ABC"))

    orch = build()
    orch.triage_agent = CascadeTriageAgent(llm_client=ScriptedLLM(fail=True))  # type: ignore[arg-type]
    res = orch.run_triage({"parents": parents, "items": items})
    check("LLM hatasında bütün maddeler 'gerekli' sayılır (eski akışa dönüş)",
          all(r["gerekli"] and r["kaynak"] == "hata" for r in res.values()) and len(res) == 3)


def test_kayan_atif() -> None:
    eski = "(1) Tekne kaydı yazılı yapılır.\n(2) Kayıt ücreti şunlardan alınır:\na) Balıkçı tekneleri.\nb) Yolcu tekneleri."
    basa = ("(1) Liman bilgileri internet sitesinde yayımlanır.\n(2) Tekne kaydı yazılı yapılır.\n"
            "(3) Kayıt ücreti şunlardan alınır:\na) Balıkçı tekneleri.\nb) Yolcu tekneleri.")
    sona = eski + "\n(3) Liman bilgileri internet sitesinde yayımlanır."
    bent = eski.replace("a) Balıkçı", "a) Römorkörler.\nb) Balıkçı").replace("b) Yolcu", "c) Yolcu")
    f1, f2a = [{"kaynak_fikra": "1", "hedef_fikra": "1"}], [{"kaynak_fikra": "1", "hedef_fikra": "2", "hedef_bent": "a"}]
    check("Başa fıkra eklenince 1. fıkra atfı kaymış sayılır", "2. fıkra oldu" in (kayan_atif(eski, basa, f1) or ""))
    check("Sona fıkra eklenince atıf yerinde kalır", kayan_atif(eski, sona, f1 + f2a) is None)
    check("Maddenin bütününe atıf kaymadan etkilenmez", kayan_atif(eski, basa, [{"kaynak_fikra": "1"}]) is None)
    check("Bent kayması yakalanır", "(b) bendi oldu" in (kayan_atif(eski, bent, f2a) or ""))
    check("Kaldırılan fıkra yakalanır", "yok" in (kayan_atif(eski, eski.split("\n(2)")[0], f2a) or ""))
    check("Yerinde yeniden yazılan fıkra kayma sayılmaz",
          kayan_atif(eski, eski.replace("Tekne kaydı yazılı yapılır.", "Başvurular elektronik sistemden alınır."), f1) is None)

    atif = "Liman Yönergesinin 5 inci maddesinin birinci fıkrasına uymayan kayıtlar reddedilir."
    uzun = "Kayıt ücreti teknelerden alınır. " * 120 + atif
    parents = {"P": {"etiket": "Üst", "eski": eski, "yeni": basa}}
    items = [{"madde_id": "A", "parent_id": "P", "metin": uzun, "atiflar": [{"atif_metni": atif, "yerler": f1}]}]
    llm = ScriptedLLM(TriageOutput(kararlar=[TriageDecision(madde_id="A", degisiklik_gerekli=False, gerekce="atıf yok")]))
    agent = CascadeTriageAgent(llm_client=llm)  # type: ignore[arg-type]
    check("Uzun maddede atıf cümlesi isteme girer", atif in agent.build_prompt(parents, items))
    res = agent.triage(parents, items)
    check("Model 'gereksiz' dese de kayan atıf 'gerekli'ye çevrilir", res["A"]["gerekli"] and res["A"]["kaynak"] == "kural")

    orch = start(LISANS_M10)
    hazir = {i["madde_id"]: i for i in orch.prepare_triage_inputs()["items"]}
    check("Ön eleme girdisinde grafikteki atıflar bulunur", bool(hazir[CAP_M7]["atiflar"]))


def main() -> None:
    print("=" * 80)
    print("ÇOK SEVİYELİ DOMİNO VE HIZLI ÖN ELEME — LLM'SİZ TEST")
    print("=" * 80)
    for fn in (test_zincir, test_budama, test_ziyaret_ve_derinlik, test_on_eleme_sonuclari, test_on_eleme_ajani, test_kayan_atif):
        print(f"\n{fn.__name__}")
        fn()
    failed = [n for n, ok in results if not ok]
    print("\n" + "-" * 80)
    print(f"{len(results) - len(failed)}/{len(results)} kontrol geçti.")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
