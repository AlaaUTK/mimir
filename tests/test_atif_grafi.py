"""
Atıf grafı testi (LLM ve ağ gerekmez): fıkra / bent atıfları, atıf biçimleri, belge adı tanıma, kütüphane dışı
mevzuat, ilişkili maddeler (sahte model), madde grafı görünümü ve bu bağların etki zincirine karışmaması.

Çalıştırma:  venv/Scripts/python.exe -m tests.test_atif_grafi
"""

from __future__ import annotations

import sys
import tempfile
import time
from pathlib import Path
from typing import Any, Dict, List

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")

import numpy as np

from app.components.graph_view import build_article_graph_data, build_full_corpus_graph_data
from src.ingestion.atif_kaliplari import FIKRA, ic_anislar, madde_anislari
from src.ingestion.citation_extractor import run_citation_extraction
from src.ingestion.iliski_kurucu import CiftKarari, CiftKararlari, iliskileri_kur, kalip_madde_mi
from src.retrieval.citation_graph import CitationGraph

sonuclar: List[bool] = []


def check(ad: str, kosul: bool, ayrinti: Any = "") -> None:
    sonuclar.append(bool(kosul))
    print(f"  {'✓' if kosul else '✗'} {ad}" + (f" — {ayrinti}" if not kosul else ""))


def madde(prefix: str, no: str, baslik: str, *fikralar: Any) -> Dict[str, Any]:
    """Her fıkra ya metin ya da (metin, {bent: metin})."""
    fs = []
    for i, f in enumerate(fikralar, start=1):
        metin, bentler = f if isinstance(f, tuple) else (f, {})
        fs.append({"fikra_no": i, "metin": metin, "bentler": [{"bent_no": k, "metin": v, "alt_bentler": []} for k, v in bentler.items()]})
    tam = " ".join(f"({f['fikra_no']}) {f['metin']} " + " ".join(f"{b['bent_no']}) {b['metin']}" for b in f["bentler"]) for f in fs)
    return {"madde_id": f"madde:{prefix}_m{no}", "madde_no": f"Madde {no}", "madde_basligi": baslik, "fikralar": fs, "tam_metin": tam}


def belge(kimlik: str, ad: str, seviye: int, maddeler: List[Dict[str, Any]]) -> Dict[str, Any]:
    return {"mevzuat_id": f"mevzuat:{kimlik}", "ad": ad, "kisa_ad": ad, "norm_turu": "Belge", "norm_seviyesi": seviye,
            "degistirilemez": seviye <= 3, "madde_prefix": kimlik, "maddeler": maddeler}


BELGELER = [
    belge("kanun_1234", "1234 sayılı Örnek Eğitim Kanunu", 2, [
        madde("kanun_1234", "5", "Kayıt", "Öğrenci kaydı yapılır.", ("Şartlar şunlardır:", {"a": "Sınav.", "b": "Diploma."})),
        madde("kanun_1234", "6", "Süre", "Süre dört yıldır."),
        madde("kanun_1234", "7", "Ücret", "Ücret alınır."),
    ]),
    belge("gecis", "Yükseköğretim Kurumlarında Programlar Arasında Geçiş ve Çift Anadal Yapılması Esaslarına İlişkin Yönetmelik", 3, [
        madde("gecis", "9", "Çift anadal şartları", "Not ortalaması en az 70 olmalıdır."),
    ]),
    belge("ana", "Örnek Üniversitesi Ana Yönetmeliği", 4, [madde("ana", "11", "Senato", "Senato esasları belirler.")]),
    belge("cap", "Örnek Üniversitesi Çift Anadal Yönergesi", 5, [
        madde("cap", "1", "Dayanak", "Bu Yönerge, Yükseköğretim Kurumlarında Programlar Arasında Geçiş ve Çift Ana Dal Yapılması Esaslarına İlişkin Yönetmelik "
              "ile Örnek Üniversitesi Ana Yönetmeliğinin 11 inci maddesine dayanılarak hazırlanmıştır."),
        madde("cap", "2", "Başvuru", "1234 sayılı Kanunun 5 inci maddesinin ikinci fıkrasının (b) bendi uygulanır.",
              ("Başvuruda:", {"a": "Örnek Eğitim Kanununun 6 ila 7 nci maddeleri aranır.", "b": "Birinci fıkradaki şart aranır."})),
        madde("cap", "3", "Koşullar", "Madde 2/2-a kapsamındaki öğrenci başvurur.", "Aynı maddenin birinci fıkrası saklıdır.",
              "Ceza Muhakemesi Kanununun 6 ncı maddesi ile 9876 sayılı Deneme Kanununun 4 üncü maddesi saklıdır."),
        madde("cap", "4", "İlişik kesme", "Not ortalaması 60'ın altına düşen öğrencinin ilişiği kesilir."),
        madde("cap", "5", "Yürürlük", "Bu Yönerge yayımı tarihinde yürürlüğe girer."),
    ]),
]
TANIM = {"kurum_adlari": ["Örnek Üniversitesi"], "belgeler": [
    {"belge_id": d["mevzuat_id"].split(":")[1], "ad": d["ad"], "norm_seviyesi": d["norm_seviyesi"]} for d in BELGELER]}


def kalip_testi() -> None:
    print("\nAtıf biçimleri")

    def oku(t: str) -> List[Any]:
        return [([(a + b + (f"/{c}" if c else ""), p.fikra, p.bent) for a, b, c, p in r.maddeler], [(p.fikra, p.bent, p.alt_bent) for p in r.parcalar])
                for r in madde_anislari(t)]

    check("fıkra ve bent listesi", oku("44 üncü maddesinin ikinci fıkrasının (b) ve (c) bentleri")[0][1] == [("2", "b", ""), ("2", "c", "")])
    check("alt bent", oku("7 nci maddesinin birinci fıkrasının (d) bendinin (2) numaralı alt bendi")[0][1] == [("1", "d", "2")])
    check("madde aralığı", [m[0] for m in oku("17 ila 21 inci madde hükümleri")[0][0]] == ["17", "18", "19", "20", "21"])
    check("kısa yazım (32/2)", oku("Madde 32/2 gereğince")[0][0] == [("32", "2", "")])
    check("fıkra numarası bentle yazılmış (4-b)", oku("7. maddesinin 4-b bendi")[0][1] == [("4", "b", "")])
    t0 = time.time()
    list(FIKRA.finditer(", ".join(f"{i} inci" for i in range(1, 60)) + " maddeleri"))
    check("uzun numara listesi arama süresini büyütmez", time.time() - t0 < 1)
    check("madde başlığı atıf sayılmaz", oku("“MADDE 7 – Özel güvenlik") == [])
    check("madde adı olmadan fıkra ve bent", [(t, p.fikra, p.bent) for _, t, p in ic_anislar("bu fıkranın (d) bendi ve üçüncü fıkra", [])] == [("bu", "", "d"), ("", "3", "")])


def cikarma_testi() -> Dict[str, Any]:
    print("\nBelge ve madde bağları")
    g = run_citation_extraction(BELGELER, TANIM)
    k = {(e["kaynak_madde_id"][6:], e["hedef_madde_id"][6:]): e for e in g["edges"]}
    y = k.get(("cap_m2", "kanun_1234_m5"), {}).get("yerler")
    check("atıf fıkra ve bendiyle tutulur", y == [{"kaynak_fikra": "1", "hedef_fikra": "2", "hedef_bent": "b"}], y)
    check("numarası yazılmayan kanun adıyla tanınır, aralık açılır", ("cap_m2", "kanun_1234_m6") in k and ("cap_m2", "kanun_1234_m7") in k, list(k))
    check("atfın yapıldığı bent tutulur", k[("cap_m2", "kanun_1234_m6")]["yerler"][0].get("kaynak_bent") == "a")
    y = k.get(("cap_m3", "cap_m2"), {}).get("yerler")
    check("kısa yazım ve 'aynı madde' aynı bağda toplanır", y == [
        {"kaynak_fikra": "1", "hedef_fikra": "2", "hedef_bent": "a"}, {"kaynak_fikra": "2", "hedef_fikra": "1"}], y)
    check("tek sözcüklü ad (Ana Yönetmeliği)", ("cap_m1", "ana_m11") in k)
    check("yazımı farklı uzun ad belgeye bağlanır", ("madde:cap_m1", "mevzuat:gecis") in {(b["kaynak_madde_id"], b["hedef_mevzuat_id"]) for b in g["belge_atiflari"]})
    dis = {d["ad"]: d["maddeler"] for d in g["dis_atiflar"]}
    check("kütüphane dışı mevzuat maddesiyle listelenir", dis == {"Ceza Muhakemesi Kanunu": ["6"], "9876 sayılı mevzuat": ["4"]}, dis)
    check("kütüphane dışı kanunun maddesi belgeye bağlanmaz", not any(a == "cap_m3" and b != "cap_m2" for a, b in k), list(k))
    check("maddenin kendi içindeki atıf", {"madde_id": "madde:cap_m2", "kaynak_fikra": "2", "kaynak_bent": "b", "hedef_fikra": "1"} in g["ic_atiflar"], g["ic_atiflar"])
    return g


class SahteModel:
    def __init__(self, hata: bool = False) -> None:
        self.cagri, self.hata = 0, hata

    def generate_structured_output(self, sistem: str, istem: str, model: Any, **_: Any) -> CiftKararlari:
        self.cagri += 1
        if self.hata:
            raise RuntimeError("servis yok")
        out = []
        for n, cift in enumerate(istem.split("### ÇİFT ")[1:], start=1):
            uygun = "Çift anadal şartları" in cift and "İlişik kesme" in cift
            out.append(CiftKarari(no=n, ortak_konu="Not ortalaması sınırı" if uygun else "", karar="AYNI_KURAL" if uygun else "YOK"))
        return CiftKararlari(kararlar=out)


def iliski_testi(g: Dict[str, Any]) -> Dict[str, Any]:
    print("\nİlişkili maddeler")
    maddeler = [m for d in BELGELER for m in d["maddeler"]]
    check("yürürlük ve dayanak kalıp maddedir, ilişik kesme değildir",
          kalip_madde_mi(BELGELER[3]["maddeler"][4]) and kalip_madde_mi(BELGELER[3]["maddeler"][0]) and not kalip_madde_mi(BELGELER[3]["maddeler"][3]))
    ids = [m["madde_id"] for m in maddeler]
    matris = np.ones((len(ids), 4), dtype=np.float32) / 2  # bütün maddeler birbirine tam benzer
    with tempfile.TemporaryDirectory() as tmp:
        yol = Path(tmp) / "onbellek.json"
        llm = SahteModel()
        r = iliskileri_kur(BELGELER, g, ids, matris, yol, llm)
        cift = [(x["kaynak_madde_id"], x["hedef_madde_id"], x["tur"], x["konu"]) for x in r]
        check("yalnızca modelin onayladığı çift kalır, yönü üst norma doğrudur", cift == [("madde:cap_m4", "madde:gecis_m9", "ust_norm", "Not ortalaması sınırı")], cift)
        ilk = llm.cagri
        iliskileri_kur(BELGELER, g, ids, matris, yol, llm)
        check("ikinci işlemede kararlar önbellekten gelir", llm.cagri == ilk > 0, (ilk, llm.cagri))
        r2 = iliskileri_kur(BELGELER, g, ids, matris, Path(tmp) / "bos.json", SahteModel(hata=True))
        check("servis yokken çok benzer çiftler 'doğrulanmadı' işaretiyle gelir", bool(r2) and all(x.get("dogrulanmadi") for x in r2))
        atifli = {(e["kaynak_madde_id"], e["hedef_madde_id"]) for e in g["edges"]}
        check("atıfla bağlı çift ilişkili listesine girmez", not any((x["kaynak_madde_id"], x["hedef_madde_id"]) in atifli for x in r2))
    return {**g, "iliskiler": r}


class SahteKulliyat:
    def __init__(self, g: Dict[str, Any]) -> None:
        self.graph = CitationGraph(g)
        self.documents_by_id = {d["mevzuat_id"]: d for d in BELGELER}
        self.doc_index = {k: {**d, "norm_seviyesi": d["norm_seviyesi"]} for k, d in self.documents_by_id.items()}
        self._m = {m["madde_id"]: {**m, "mevzuat_id": d["mevzuat_id"], "mevzuat_adi": d["ad"], "norm_seviyesi": d["norm_seviyesi"],
                                   "degistirilemez": d["degistirilemez"]} for d in BELGELER for m in d["maddeler"]}

    def get_article(self, madde_id: str) -> Any:
        return self._m.get(madde_id)

    def document_of(self, madde_id: str) -> Any:
        return self.doc_index.get((self._m.get(madde_id) or {}).get("mevzuat_id"))


def gorunum_testi(g: Dict[str, Any]) -> None:
    print("\nGraf görünümü")
    k = SahteKulliyat(g)
    v = build_article_graph_data(k, "madde:cap_m2")
    dugum = {n["id"] for n in v["nodes"]}
    check("fıkra ve bentler düğüm olur", {"madde:cap_m2#f1", "madde:cap_m2#f2", "madde:cap_m2#f2ba"} <= dugum, dugum)
    check("atıf, yapıldığı bentten çıkar", any(e["from"] == "madde:cap_m2#f2ba" and e["to"] == "madde:kanun_1234_m6" for e in v["edges"]))
    check("gelen atıf, gösterdiği bende bağlanır", any(e["from"] == "madde:cap_m3" and e["to"] == "madde:cap_m2#f2ba" for e in v["edges"]))
    check("bütün kenarların uçları grafta", all(e["from"] in dugum and e["to"] in dugum for e in v["edges"]))
    v = build_article_graph_data(k, "madde:cap_m3")
    check("kütüphane dışı mevzuat düğümü ve listesi", sum(n["tur"] == "dis" for n in v["nodes"]) == 2 == len(v["baglar"]["dis"]))
    v = build_article_graph_data(k, "madde:cap_m4")
    check("ilişkili madde konusuyla listelenir", [(x["madde_id"], x["konu"]) for x in v["baglar"]["iliskili"]] == [("madde:gecis_m9", "Not ortalaması sınırı")])
    v = build_full_corpus_graph_data(k, "mevzuat:cap")
    check("belge grafında bütün maddeler ve üç bağ türü var", {f"madde:cap_m{i}" for i in range(1, 6)} <= {n["id"] for n in v["nodes"]}
          and {"atif", "iliski", "belge"} == {e["grup"] for e in v["edges"]}, {e["grup"] for e in v["edges"]})
    check("ilişkili maddeler etki zincirine girmez", k.graph.in_edges("madde:gecis_m9") == [] and k.graph.out_edges("madde:cap_m4") == []
          and "madde:gecis_m9" not in k.graph.dependents)


def main() -> None:
    kalip_testi()
    g = iliski_testi(cikarma_testi())
    gorunum_testi(g)
    print(f"\n{sum(sonuclar)}/{len(sonuclar)} kontrol geçti.")
    sys.exit(0 if all(sonuclar) else 1)


if __name__ == "__main__":
    main()
