"""
Son kontrol için LLM'siz test (src/agents/test_son_kontrol.py).

Gerçek külliyat ve atıf grafı kullanılır; LLM ve vektör araması sahte sürümlerle değiştirilir.
Sınananlar:
  - Fıkra/bent yapısının çıkarılması, kaldırılan ve numarası kayan parçaların bulunması
  - Bozuk atıflar: ÇAP m.7 (Geçici 1 → 4-b, Geçici 2 → 4-c), Lisans m.28 (Geçici 2 → 3. fıkra)
  - Yalnızca metni değişen maddede yanlış alarm olmaması
  - Anlamsal aday süzgeci (değişen, grafta komşu, üst norm ve düşük skorlu maddeler elenir)
  - LLM denetimi: sonuçların rapora yazılması, atlanan maddenin "UYARI" sayılması, LLM hatasında
    kontrolün durmaması
  - Orkestratör: run_full_legislation_check raporunda `final_review`, genel durum ve Senato özeti
Çalıştırma:  python -m src.agents.test_son_kontrol
"""

from __future__ import annotations

import os as _ortam

_ortam.environ.setdefault("VARSAYILAN_KUTUPHANE", "odtu")  # sorular ve beklenen maddeler bu kütüphaneye göre yazılmıştır

import os as _os

# Bu test domino davranışını sınar; eş madde aşaması ayrı testte (test_es_madde).
_os.environ.setdefault("MEVZUAT_ES_MADDE", "0")

import re
import sys
from pathlib import Path
from typing import Any, Dict, List

PROJECT_ROOT = Path(__file__).resolve().parents[2]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.agents.final_check import (  # noqa: E402
    ArticleVerdict,
    ConsistencyFinding,
    FinalReviewOutput,
    RelatedVerdict,
    UpperNormCheck,
    UpperNormCheckOutput,
    build_review_prompt,
    check_broken_references,
    find_part_references,
    find_related_candidates,
    parse_structure,
    run_final_review,
    structure_changes,
)
from src.agents.test_degisiklik_akisi import build  # noqa: E402

CAP_M7 = "madde:odtu_cift_anadal_m7"
CAP_GM1 = "madde:odtu_cift_anadal_gm1"
CAP_GM2 = "madde:odtu_cift_anadal_gm2"
LISANS_M28 = "madde:odtu_lisans_m28"
LISANS_GM2 = "madde:odtu_lisans_gm2"
LISANS_M35 = "madde:odtu_lisans_m35"

results: List[tuple] = []


def check(name: str, cond: bool, detail: str = "") -> None:
    results.append((name, cond))
    print(f"  [{'GEÇTİ' if cond else 'KALDI'}] {name}" + (f" — {detail}" if detail and not cond else ""))


ORCH = build()
DL = ORCH.session.doc_loader
EDGES = ORCH.local_graph_edges


def item(madde_id: str, final_fn) -> Dict[str, Any]:
    art = DL.get_article(madde_id)
    return {
        "madde_id": madde_id, "mevzuat_id": art["mevzuat_id"], "etiket": art["madde_no"],
        "madde_no": art["madde_no"], "original_text": art["tam_metin"], "final_text": final_fn(art["tam_metin"]),
    }


def drop_cap_f3(t: str) -> str:
    t = re.sub(r"\(3\)[^\n]*\n", "", t)
    for k in range(4, 10):
        t = t.replace(f"({k})", f"({k - 1})")
    return t


def drop_cap_4b(t: str) -> str:
    t = re.sub(r"\nb\) Öğrencinin kayıtlı[^\n]*", "", t)
    return t.replace("\nc) Öğrencinin ana dal", "\nb) Öğrencinin ana dal").replace("\nç) İlgili", "\nc) İlgili")


def drop_lisans_f3(t: str) -> str:
    return re.sub(r"\(3\)[\s\S]*?(?=\(4\)|$)", "", t)


# ----------------------------------------------------------------------
def test_yapi() -> None:
    s = parse_structure(DL.get_article(CAP_M7)["tam_metin"])
    check("ÇAP m.7: 8 fıkra bulunur", [f["no"] for f in s] == list(range(1, 9)), str([f["no"] for f in s]))
    check("ÇAP m.7: 4. fıkrada a, b, c, ç bentleri", list(s[3]["bents"]) == ["a", "b", "c", "ç"], str(list(s[3]["bents"])))
    ch = structure_changes(DL.get_article(CAP_M7)["tam_metin"], drop_cap_f3(DL.get_article(CAP_M7)["tam_metin"]))
    check("3. fıkra çıkarılınca: 3 KALDIRILDI, 4 → 3 kaydı",
          ch.get((3, None), {}).get("durum") == "KALDIRILDI" and ch.get((4, None), {}).get("yeni") == (3, None))
    ch = structure_changes(DL.get_article(CAP_M7)["tam_metin"], drop_cap_4b(DL.get_article(CAP_M7)["tam_metin"]))
    check("4-b çıkarılınca: 4-b KALDIRILDI, 4-c → 4-b kaydı",
          ch.get((4, "b"), {}).get("durum") == "KALDIRILDI" and ch.get((4, "c"), {}).get("yeni") == (4, "b"), str(ch))
    orig = DL.get_article(CAP_M7)["tam_metin"]
    check("Yalnızca metin değişince yapı değişikliği yok", structure_changes(orig, orig.replace("3,00", "2,80")) == {})


def test_atif_bicimleri() -> None:
    r = find_part_references("Bu yönergenin 7. maddesinin 4-b bendi uygulanır.", 7, True)
    check("'7. maddesinin 4-b bendi' okunur", r and (r[0]["fikra"], r[0]["bent"]) == (4, "b"), str(r))
    r = find_part_references("28 inci maddenin üçüncü fıkrası uygulanır.", 28, True)
    check("'28 inci maddenin üçüncü fıkrası' okunur", r and (r[0]["fikra"], r[0]["bent"]) == (3, None), str(r))
    r = find_part_references("4 üncü maddesinin birinci fıkrasının (b) bendi kapsamında", 4, True)
    check("'4 üncü maddesinin birinci fıkrasının (b) bendi' okunur", r and (r[0]["fikra"], r[0]["bent"]) == (1, "b"), str(r))
    r = find_part_references("Kanunun 7 nci maddesinin ikinci fıkrası", 7, True)
    check("Aynı belgede 'Kanunun 7 nci maddesi' sayılmaz", r == [], str(r))
    r = find_part_references("17 nci maddesinin ikinci fıkrası", 7, True)
    check("'17 nci madde', 7. madde sanılmaz", r == [], str(r))


def test_bozuk_atiflar() -> None:
    f = check_broken_references([item(CAP_M7, drop_cap_f3)], DL, EDGES)
    by = {x["atif_yapan_id"]: x for x in f}
    check("ÇAP 3. fıkra çıkarıldı → Geçici 1 ve Geçici 2 bulunur", set(by) == {CAP_GM1, CAP_GM2}, str(list(by)))
    check("Geçici 1 için 'numarası kaydı' açıklaması", "3. fıkranın (b) bendi oldu" in by.get(CAP_GM1, {}).get("sorun", ""))
    f = check_broken_references([item(CAP_M7, drop_cap_4b)], DL, EDGES)
    by = {x["atif_yapan_id"]: x for x in f}
    check("ÇAP 4-b çıkarıldı → Geçici 1 'kaldırıldı'", "kaldırıldı" in by.get(CAP_GM1, {}).get("sorun", ""))
    check("ÇAP 4-b çıkarıldı → Geçici 2 '4-c artık 4-b'", "4. fıkranın (b) bendi oldu" in by.get(CAP_GM2, {}).get("sorun", ""))
    f = check_broken_references([item(LISANS_M28, drop_lisans_f3)], DL, EDGES)
    check("Lisans m.28/3 çıkarıldı → Geçici 2 bulunur", [x["atif_yapan_id"] for x in f] == [LISANS_GM2], str(f))
    f = check_broken_references([item(CAP_M7, lambda t: t.replace("3,00", "2,80"))], DL, EDGES)
    check("Yalnızca metin değişikliğinde bozuk atıf yok", f == [], str(f))
    # Atıf yapan madde de değiştirildiyse SON metni taranır (Geçici 1 düzeltilmişse uyarı kalkar)
    gm1 = item(CAP_GM1, lambda t: t.replace("4-b", "3-b"))
    f = check_broken_references([item(CAP_M7, drop_cap_f3), gm1], DL, EDGES)
    check("Geçici 1 yeni numaraya göre düzeltildiyse uyarı kalkar", CAP_GM1 not in {x["atif_yapan_id"] for x in f}, str(f))


class FakeVectorRetriever:
    def __init__(self, hits: List[Dict[str, Any]]) -> None:
        self.hits = hits
        self.queries: List[str] = []

    def _vector_search(self, query: str, top_k: int = 15) -> List[Dict[str, Any]]:
        self.queries.append(query)
        return self.hits


def test_ilgili_adaylar() -> None:
    changed = [item(CAP_M7, lambda t: t.replace("3,00", "2,80"))]
    hits = [
        {"madde_id": CAP_M7, "vektor_skoru": 0.9},                         # değişen maddenin kendisi
        {"madde_id": CAP_GM1, "vektor_skoru": 0.8},                        # grafta komşu
        {"madde_id": "madde:yok_gecis_m17", "vektor_skoru": 0.8},          # üst norm (seviye 2)
        {"madde_id": "madde:odtu_yandal_m7", "vektor_skoru": 0.7},         # aday
        {"madde_id": "madde:odtu_lisans_m11", "vektor_skoru": 0.2},        # düşük skor
    ]
    ret = FakeVectorRetriever(hits)
    out = find_related_candidates(changed, ret, DL, EDGES)
    check("Aday süzgeci: yalnızca yan dal m.7 kalır", [o["madde_id"] for o in out] == ["madde:odtu_yandal_m7"], str([o["madde_id"] for o in out]))
    check("Arama sorgusu değişen cümleden kurulur", "2,80" in ret.queries[0], ret.queries[0][:120])

    class Broken:
        def _vector_search(self, *a, **k):
            raise RuntimeError("gömme servisi yok")
    check("Gömme servisi yoksa denetim boş liste döner", find_related_candidates(changed, Broken(), DL, EDGES) == [])


class FakeReviewLLM:
    def __init__(self, out: Any = None, error: bool = False) -> None:
        self.out, self.error, self.calls = out, error, []

    def generate_structured_output(self, system_prompt, user_prompt, response_model, **kw):
        self.calls.append({"prompt": user_prompt, **kw})
        if self.error:
            raise RuntimeError("EvrenLLMClient: zaman aşımı")
        return self.out


def test_llm_denetimi() -> None:
    changed = [item(CAP_M7, lambda t: t.replace("3,00", "2,80")), item(LISANS_M35, lambda t: t + " Başvurular elektronik ortamda yapılır.")]
    uppers = {CAP_M7: [{"etiket": "YÖK Geçiş m.17", "metin": "en az 100 üzerinden 70"}]}
    ret = FakeVectorRetriever([{"madde_id": "madde:odtu_yandal_m7", "vektor_skoru": 0.7}])
    out = FinalReviewOutput(
        madde_degerlendirmeleri=[ArticleVerdict(madde_id=CAP_M7, ust_norm_uyumu="UYARI", gerekce="2,80 = 72; sınıra yakın.")],
        tutarlilik_bulgulari=[ConsistencyFinding(maddeler=[CAP_M7, LISANS_M35], aciklama="test çelişkisi"),
                              ConsistencyFinding(maddeler=[CAP_M7, LISANS_M35], aciklama="eski fark", onceden_var=True)],
        ilgili_maddeler=[RelatedVerdict(madde_id="madde:odtu_yandal_m7", gozden_gecirilmeli=True, gerekce="benzer şart")],
        genel_degerlendirme="Paket genel olarak uygun.",
    )
    llm = FakeReviewLLM(out)
    r = run_final_review(changed, uppers, DL, EDGES, retriever=ret, llm_client=llm)
    check("İnceleme + işaretlenen madde için üst norm engeli denetimi, ikisi de düşünmesiz", len(llm.calls) == 2 and all(c.get("thinking") is False for c in llm.calls))
    check("İstemde son metin, üst norm ve aday madde var",
          all(k in llm.calls[0]["prompt"] for k in ("SON METİN", "YÖK Geçiş m.17", "madde:odtu_yandal_m7")))
    v = {x["madde_id"]: x for x in r["madde_degerlendirmeleri"]}
    check("Modelin değerlendirmesi rapora yazılır", v[CAP_M7]["kod"] == "UYARI")
    check("Modelin atladığı madde 'UYARI' sayılır", v[LISANS_M35]["kod"] == "UYARI" and "alınamadı" in v[LISANS_M35]["gerekce"])
    check("Tutarlılık bulgusunda kimlikler etikete çevrilir", r["tutarlilik_bulgulari"][0]["maddeler"] == ["Madde 7", "Madde 35"], str(r["tutarlilik_bulgulari"]))
    check("Gözden geçirilmeli denen aday rapora girer", [m["madde_id"] for m in r["ilgili_maddeler"]] == ["madde:odtu_yandal_m7"])
    check("Önceden var olan tutarsızlık raporda işaretlidir", [f["onceden_var"] for f in r["tutarlilik_bulgulari"]] == [False, True])
    check("Sorun sayısı: 2 uyarı + 1 tutarlılık + 1 ilgili = 4", r["sorun_sayisi"] == 4, str(r["sorun_sayisi"]))
    check("llm_durumu TAMAM", r["llm_durumu"] == "TAMAM")

    r = run_final_review(changed, uppers, DL, EDGES, retriever=ret, llm_client=FakeReviewLLM(error=True))
    check("LLM hatasında kontrol durmaz, durum HATA", r["llm_durumu"] == "HATA" and r["madde_degerlendirmeleri"] == [])
    check("LLM hatasında anlamsal adaylar elle bakılsın diye listelenir", len(r["ilgili_maddeler"]) == 1)

    prompt = build_review_prompt([item(CAP_M7, drop_cap_f3)], {}, [], ["Geçici 1: atıf kaydı"])
    check("Kural bulguları istemde bilgi olarak yer alır", "KURAL TABANLI" in prompt and "Geçici 1" in prompt)


def test_ust_norm_engeli() -> None:
    changed = [item(CAP_M7, lambda t: t.replace("3,00", "2,80"))]
    YANDAL, YOK = "madde:odtu_yandal_m7", "madde:yok_gecis_m19"
    out = FinalReviewOutput(
        madde_degerlendirmeleri=[ArticleVerdict(madde_id=CAP_M7, ust_norm_uyumu="UYUMLU", gerekce="uygun")],
        ilgili_maddeler=[RelatedVerdict(madde_id=YANDAL, gozden_gecirilmeli=True, gerekce="farklı sınır")],
        genel_degerlendirme="Test.",
    )

    class IkiAdimliLLM(FakeReviewLLM):
        def __init__(self, ust_norm_id, engel=True, hata=False):
            super().__init__(out)
            self.ust, self.engel, self.hata = ust_norm_id, engel, hata

        def generate_structured_output(self, system_prompt, user_prompt, response_model, **kw):
            super().generate_structured_output(system_prompt, user_prompt, response_model, **kw)
            if response_model is not UpperNormCheckOutput:
                return self.out
            if self.hata:
                raise RuntimeError("zaman aşımı")
            return UpperNormCheckOutput(maddeler=[UpperNormCheck(
                madde_id=YANDAL, gereken_degisiklik="2,50 → 2,80", engel=self.engel, ust_norm_id=self.ust, gerekce="üst sınır")])

    def kos(llm):
        ret = FakeVectorRetriever([{"madde_id": YANDAL, "vektor_skoru": 0.7}])
        ret.similar_upper_norms = lambda mid: ["madde:yok_gecis_m17"] if mid == CAP_M7 else []
        return run_final_review(changed, {}, DL, EDGES, retriever=ret, llm_client=llm)["ilgili_maddeler"][0].get("ust_norm_engeli")

    llm = IkiAdimliLLM(YOK)
    e = kos(llm)
    check("Farkı üst normdan gelen madde işaretlenir", bool(e) and e["madde_id"] == YOK and bool(e["etiket"]), str(e))
    check("Grafta üst normu olmayan değişen maddeye benzer üst norm verilir", "YÖK Geçiş" in llm.calls[0]["prompt"] or "Madde 17" in llm.calls[0]["prompt"])
    check("Engel denetimine maddenin üst normu verilir", YOK in llm.calls[1]["prompt"])
    check("Listede olmayan üst norm gösterilirse engel sayılmaz", kos(IkiAdimliLLM("madde:uydurma_m1")) is None)
    check("Değişiklik serbestse madde düzenlenebilir kalır", kos(IkiAdimliLLM(YOK, engel=False)) is None)
    check("Engel denetimi hata verirse bulgu yine gösterilir", kos(IkiAdimliLLM(YOK, hata=True)) is None)


def test_onbellekte_ust_norm() -> None:
    """Bağlı maddenin önbelleğinde yalnızca ana maddenin yeni metni varken denetçi üst normları da görür."""
    orch = build()
    orch.session.open_article(CAP_M7, neighbor_count=2)
    yeni = {**DL.get_article(LISANS_M28), "tam_metin": "PAKETTEKİ YENİ METİN"}
    orch.session.cache_retrieval_context(madde_id=CAP_M7, context_articles=[yeni], impact_analysis={})
    ctx = orch._ensure_article_and_context_loaded(target_madde_id=CAP_M7, search_query="x")["context_articles"]  # noqa: SLF001
    by = {c["madde_id"]: c for c in ctx}
    check("Önbellekte eksik olan üst norm bağlama eklenir", "madde:yok_gecis_m17" in by and CAP_M7 in by, str(list(by)))
    check("Paketteki yeni metin korunur", by[LISANS_M28]["tam_metin"] == "PAKETTEKİ YENİ METİN")


def test_orkestrator() -> None:
    orch = build()
    orch._ensure_article_and_context_loaded(target_madde_id=CAP_M7, search_query=CAP_M7)  # noqa: SLF001
    orig = orch.session.get_original_version(CAP_M7).draft_text
    orch.session.apply_edit_for_article(CAP_M7, "3. fıkrayı çıkar", drop_cap_f3(orig))
    orch.session.record_article_decision("ONAYLANDI")
    llm = FakeReviewLLM(FinalReviewOutput(
        madde_degerlendirmeleri=[ArticleVerdict(madde_id=CAP_M7, ust_norm_uyumu="IHLAL", gerekce="test ihlali")],
        genel_degerlendirme="Test.",
    ))
    orch.llm_client = llm
    orch.retriever = FakeVectorRetriever([])
    rep = orch.run_full_legislation_check()
    fr = rep.get("final_review") or {}
    check("Raporda final_review var", bool(fr) and fr.get("llm_durumu") == "TAMAM", str(fr.get("llm_durumu")))
    check("Raporda Geçici 1 ve Geçici 2 bozuk atıf olarak var",
          {b["atif_yapan_id"] for b in fr.get("bozuk_atiflar", [])} == {CAP_GM1, CAP_GM2})
    check("Genel durum: inceleme önerilen maddeler var", rep["overall_status"] == "INCELEME_ONERILEN_MADDELER_VAR")
    check("LLM 'IHLAL' dediyse Senato özeti 'aşan husus yok' demez",
          "tespit edilmemiştir" not in rep["senate_summary"]["genel_gerekce"] and "aykırılık şüphesi" in rep["senate_summary"]["genel_gerekce"])


def main() -> None:
    print("=" * 80)
    print("GERÇEK SON KONTROL — LLM'SİZ TEST")
    print("=" * 80)
    for fn in (test_yapi, test_atif_bicimleri, test_bozuk_atiflar, test_ilgili_adaylar, test_llm_denetimi, test_ust_norm_engeli, test_onbellekte_ust_norm, test_orkestrator):
        print(f"\n{fn.__name__}")
        fn()
    failed = [n for n, ok in results if not ok]
    print("\n" + "-" * 80)
    print(f"{len(results) - len(failed)}/{len(results)} kontrol geçti.")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
