"""
Belge metni testi (tests/test_belge_metni.py). LLM ve sunucu gerekmez; küçük PDF'ler test sırasında üretilir.

Numarasız fıkralar, sayfa altı dipnotları, "a." bentleri, onay tablosu, ekler ve tabloları, eklere yapılan atıflar
ve bulunamayan atıfların nedenleri sınanır.
"""

from __future__ import annotations

import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, List, Tuple

import pymupdf

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from src.ingestion.auto_parser import belge_ayristir  # noqa: E402
from src.ingestion.citation_extractor import run_citation_extraction  # noqa: E402
from src.ingestion.ek_okuyucu import govdeyi_ayir  # noqa: E402
from src.library.build import _neden_yaz  # noqa: E402

gecen, toplam = 0, 0
SOL, GIRINTI = 71, 106


def check(ad: str, kosul: Any, ayrinti: str = "") -> None:
    global gecen, toplam
    toplam += 1
    gecen += bool(kosul)
    print(f"  [{'OK' if kosul else 'HATA'}] {ad}" + (f" ({ayrinti})" if ayrinti and not kosul else ""))


def pdf(yol: Path, sayfalar: List[List[Tuple[Any, ...]]], tablolar: Dict[int, List[List[str]]] = {}) -> None:
    """Satır: (x, metin[, punto[, dipnot no[, y]]]). Tablo, sayfanın alt yarısına çizgili olarak konur."""
    font = next(p for p in (Path("C:/Windows/Fonts/times.ttf"), Path("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf")) if p.exists())
    doc = pymupdf.open()
    for n, satirlar in enumerate(sayfalar):
        page = doc.new_page()
        y = 80.0
        for x, metin, *ek in satirlar:
            punto = ek[0] if ek else 12
            yer = ek[2] if len(ek) > 2 else y
            if len(ek) > 1 and ek[1]:
                page.insert_text((x, yer - 4), str(ek[1]), fontsize=7, fontname="T", fontfile=str(font))
                x += 5
            page.insert_text((x, yer), metin, fontsize=punto, fontname="T", fontfile=str(font))
            y = max(y, yer) + 18
        for i, satir in enumerate(tablolar.get(n, [])):
            for j, hucre in enumerate(satir):
                kutu = pymupdf.Rect(71 + j * 120, 450 + i * 24, 191 + j * 120, 474 + i * 24)
                page.draw_rect(kutu)
                page.insert_text((kutu.x0 + 4, kutu.y0 + 16), hucre, fontsize=8, fontname="T", fontfile=str(font))
    doc.save(yol)


def belge(dosya: str, kimlik: str, seviye: int, **ek: Any) -> Dict[str, Any]:
    return {"belge_id": kimlik, "madde_prefix": kimlik, "ad": ek.pop("ad"), "dosya": dosya, "norm_seviyesi": seviye,
            "norm_turu": "x", "ayristirma": "otomatik", **ek}


def main() -> None:
    print("BELGE METNİ TESTİ")
    with tempfile.TemporaryDirectory() as tmp:
        klasor = Path(tmp)
        kanun = belge("k.pdf", "kanun_9999", 2, ad="9999 sayılı Deneme Kanunu", mulga_ayikla=True)
        pdf(klasor / "k.pdf", [[
            (GIRINTI, "İzin süreleri"),
            (GIRINTI, "Madde 1 - İşyerinde en az bir yıl çalışmış olan işçilere her yıl düzenli olarak ücretli izin"),
            (SOL, "verilir."),
            (GIRINTI, "İzin hakkından vazgeçilemez."),
            (GIRINTI, "İşçilere verilecek izin süresi, işyerinde geçen ve bu Kanuna göre hesaplanan"),
            (SOL, "hizmet süresi;"),
            (GIRINTI, "a) Bir yıldan beş yıla kadar olanlara ondört günden,"),
            (GIRINTI, "b) Beş yıldan fazla olanlara yirmi günden,"),
            (GIRINTI, "Az olamaz. Yer altında çalışanların izin süreleri dörder gün artırılır."),
            (GIRINTI, "(Değişik dördüncü fıkra: 1/1/2020-1/1 md.) Süreler sözleşme ile artırılabilir."),
            (SOL, "2/7/2018 tarihli ve 700 sayılı KHK ile bu fıkrada yer alan ibare değiştirilmiştir ve", 10.9, 1, 740),
        ], [
            (GIRINTI, "Görevler"),
            (GIRINTI, "Madde 2 - (Değişik: 1/1/2020-1/2 md.)"),
            (GIRINTI, "a. (Ek: 1/1/2021-1/3 md.) Kurul planlar hazırlar:"),
            (GIRINTI, "(1) Yıllık planı yapar."),
            (GIRINTI, "(2) Beş yıllık planı yapar."),
            (GIRINTI, "b. Kurul 1 inci maddedeki izinleri izler, 7 nci ve 3 üncü maddeleri uygular."),
            (GIRINTI, "Bu maddenin uygulanmasına ilişkin usul ve esaslar Bakanlık tarafından çıkarılacak"),
            (SOL, "yönetmelikle düzenlenir."),
            (GIRINTI, "Madde 3 - (Mülga: 1/1/2022-2/1 md.)"),
            (GIRINTI, "Yürütme"),
            (GIRINTI, "Madde 4 - Bu Kanunu Cumhurbaşkanı yürütür."),
            (SOL, "dipnotun önceki sayfadan devam eden son satırı metne işlenmiştir.", 10.9, None, 760),
        ]])
        doc, _ = belge_ayristir(klasor / "k.pdf", kanun)
        m = {x["madde_no"]: x for x in doc["maddeler"]}
        f1 = m["Madde 1"]["fikralar"]
        check("numarasız paragraflar ayrı fıkra", [f["fikra_no"] for f in f1] == [1, 2, 3, 4], str([f["metin"] for f in f1]))
        check("alt satıra sarkan cümle aynı fıkrada", f1[0]["metin"].endswith("ücretli izin verilir."))
        check("bentlerden sonra tamamlanan cümle yeni fıkra değil",
              [b["bent_no"] for b in f1[2]["bentler"]] == ["a", "b"] and "Az olamaz." in f1[2]["bentler"][1]["metin"])
        check("\"dördüncü fıkra\" notu dördüncü fıkrada", f1[3]["metin"].startswith("(Değişik dördüncü fıkra"))
        metin = " ".join(x["tam_metin"] for x in doc["maddeler"])
        check("dipnot metne karışmaz", "700 sayılı KHK" not in metin)
        check("sonraki sayfaya taşan dipnot da atılır", "dipnotun önceki" not in metin)
        (klasor / "c.txt").write_text(
            "MADDE 1- (1) Dosya açılır.(1)\n______________\n(1) 15/6/2019 tarihli ve 1 sayılı Kararla bu fıkrada yer alan\nibare kaldırılmıştır.\n"
            "(2) Dosya saklanır.\nM ADDE 2 - (1) Kayıt tutulur.\nMADDE 3- (1) Rektör yürütür.\n______________\nson not\n", encoding="utf-8")
        doc_c, _ = belge_ayristir(klasor / "c.txt", belge("c.txt", "cizgi", 5, ad="Çizgi Yönergesi"))
        metin_c = " ".join(x["tam_metin"] for x in doc_c["maddeler"])
        check("dipnot çizgisi belgeyi bitirmez, dipnot metne girmez; dağınık \"M ADDE\" tanınır", len(doc_c["maddeler"]) == 3 and "Dosya saklanır." in metin_c
              and "kaldırılmıştır" not in metin_c and "son not" not in metin_c, metin_c)
        f2 = m["Madde 2"]["fikralar"]
        check("\"a.\" bentleri ve (1) alt sıraları; bentten sonraki paragraf bentte kalır",
              len(f2) == 1 and [b["bent_no"] for b in f2[0]["bentler"]] == ["a", "b"] and len(f2[0]["bentler"][0]["alt_bentler"]) == 2)
        check("bent yazımı korunur", "\na. (Ek:" in m["Madde 2"]["tam_metin"] and "\n(2) Beş" in m["Madde 2"]["tam_metin"])
        check("mülga madde listesi", doc["yururlukte_olmayan"] == ["madde:kanun_9999_m3"])
        check("yürütme maddesi kalır", "Madde 4" in m)

        yonerge = belge("y.pdf", "deneme_yonergesi", 5, ad="Deneme Yönergesi")
        pdf(klasor / "y.pdf", [[
            (GIRINTI, "Amaç"),
            (GIRINTI, "MADDE 1- (1) Bu Yönergenin amacı izinleri düzenlemektir."),
            (GIRINTI, "Başvuru"),
            (GIRINTI, "MADDE 2- (1) Başvuru Ek-1’de yer alan form ile yapılır."),
            (GIRINTI, "Yürürlük"),
            (GIRINTI, "MADDE 3- (1) Bu Yönerge onaylandığı tarihte yürürlüğe girer."),
            (GIRINTI, "Yürütme"),
            (GIRINTI, "MADDE 4- (1) Bu Yönergeyi Rektör yürütür."),
            (200, "Kabul Edildiği Senato Toplantısının"), (200, "Tarihi"), (300, "Sayısı"), (200, "11.10.2019"), (300, "15"),
        ], [
            (SOL, "EK-1"), (SOL, "İzin Başvuru Formu"), (SOL, "MADDE 1- Formdaki örnek 2 nci maddenin birinci fıkrası."),
        ]], {1: [["Ünvan", "Gün", "Ücret"], ["Uzman", "14", "1,5"], ["Memur", "20", "2"]]})
        y, rapor = belge_ayristir(klasor / "y.pdf", yonerge)
        adlar = [x["madde_no"] for x in y["maddeler"]]
        check("ek ayrı birim; ekteki örnek madde belgenin maddesi değil", adlar == ["Madde 1", "Madde 2", "Madde 3", "Madde 4", "Ek-1"], str(adlar))
        ek = y["maddeler"][-1]
        check("tablo satırları hücreleriyle", "Uzman | 14 | 1,5" in ek["tam_metin"] and ek["madde_basligi"] == "İzin Başvuru Formu", ek["tam_metin"])
        check("onay tablosu maddeye karışmaz, belgede saklanır",
              y["maddeler"][3]["tam_metin"].endswith("yürütür.") and "11.10.2019" in y["onay_bilgisi"])
        check("eki olan belgede kapsama uyarısı yok", rapor["uyarilar"] == [], str(rapor["uyarilar"]))

        yururlukte_olmayan = set(doc.pop("yururlukte_olmayan"))
        graf = run_citation_extraction([doc, y], {"kurum_adlari": [], "belgeler": [kanun, yonerge]})
        kenarlar = {(e["kaynak_madde_id"], e["hedef_madde_id"]) for e in graf["edges"]}
        check("eke yapılan atıf bağlanır", ("madde:deneme_yonergesi_m2", "madde:deneme_yonergesi_ek1") in kenarlar)
        check("ekteki örnek metin belgenin maddesine atıf sayılmaz",
              not any(k.endswith("_ek1") for k, _ in kenarlar) and not any(a["madde_id"].endswith("_ek1") for a in graf.get("ic_atiflar", [])))
        nedenler = _neden_yaz(graf, set(), yururlukte_olmayan)
        check("bulunamayan atfın nedeni yazılır", nedenler == {"yururlukte_degil": 1, "belgede_yok": 1}, str(graf["cozumlenemeyen_atiflar"]))

    satirlar = ["MADDE 1- (1) Uygulamayı Müdür yürütür.", "MADDE 2- (1) Ek-1 sayılı cetvelde gösterilir.", "MADDE 3- (1) Son."]
    check("metin ortasındaki \"yürütür\" belgeyi bitirmez", govdeyi_ayir(satirlar)[0] == satirlar)

    print(f"{gecen}/{toplam} kontrol geçti.")
    if gecen != toplam:
        sys.exit(1)


if __name__ == "__main__":
    main()
