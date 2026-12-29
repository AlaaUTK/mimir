"""Gereksinim listesini ve alt sistem paketlerini Word olarak yazar (src/sartname/word.py)."""

from __future__ import annotations

import io
from typing import Any, Dict, List

from docx import Document
from docx.enum.section import WD_ORIENT

from src.sartname.extractor import TUR_ADLARI
from src.sartname.grouper import GENEL


def _kaydet(doc: Any) -> bytes:
    tampon = io.BytesIO()
    doc.save(tampon)
    return tampon.getvalue()


def _yer(m: Dict[str, Any]) -> str:
    return (m["no"] or m["baslik"]) + (f" (s. {m['sayfa']})" if m["sayfa"] else "")


def _gereksinim_tablosu(doc: Any, belge: Dict[str, Any], gereksinimler: List[Dict[str, Any]]) -> None:
    maddeler = {m["id"]: m for m in belge["maddeler"]}
    tablo = doc.add_table(rows=1, cols=5)
    tablo.style = "Table Grid"
    for h, ad in zip(tablo.rows[0].cells, ("Madde", "Tür", "Gereksinim", "Değer", "Şartnamedeki ifade")):
        h.text = ad
        h.paragraphs[0].runs[0].bold = True
    for g in gereksinimler:
        alinti = g["alinti"] if g["dogrulandi"] else f"[Kontrol edin: metinle birebir eşleşmedi] {g['alinti']}"
        for h, metin in zip(tablo.add_row().cells, (_yer(maddeler[g["madde_id"]]), TUR_ADLARI[g["tur"]], g["ozet"], g["deger"], alinti)):
            h.text = metin


def gereksinim_word(belge: Dict[str, Any]) -> bytes:
    doc = Document()
    b = doc.sections[0]
    b.orientation, b.page_width, b.page_height = WD_ORIENT.LANDSCAPE, b.page_height, b.page_width
    doc.add_heading(f"Gereksinim listesi: {belge['ad']}", level=1)
    doc.add_paragraph(f"{belge['tur_adi']} · {len(belge['gereksinimler'])} gereksinim · {belge['madde_sayisi']} madde")
    if belge["islenen_sayisi"] < belge["madde_sayisi"]:
        doc.add_paragraph(
            f"DİKKAT: Liste eksiktir; {belge['madde_sayisi'] - belge['islenen_sayisi']} madde henüz incelenmedi."
        ).runs[0].bold = True
    doc.add_paragraph("Yapay zekâ ile çıkarılmıştır; kullanmadan önce şartnamenin aslıyla karşılaştırın.")
    _gereksinim_tablosu(doc, belge, belge["gereksinimler"])
    return _kaydet(doc)


def grup_word(belge: Dict[str, Any], gid: str) -> bytes:
    """Bir alt sistemin paketi: kendi maddeleri, onu da ilgilendiren maddeler, genel hükümler ve gereksinimler."""
    g = belge["gruplama"]
    adlar = {x["id"]: x["ad"] for x in g["gruplar"]}
    grup = next(x for x in g["gruplar"] if x["id"] == gid)
    atama = g["atama"]
    doc = Document()
    doc.add_heading(grup["ad"], level=1)
    doc.add_paragraph(f"Kaynak: {belge['ad']} ({belge['tur_adi']})")
    for etiket, deger in (("Kapsam", grup["aciklama"]), ("Alt yüklenici", grup["yuklenici"]), ("Uygun uzmanlık", grup["uzmanlik"])):
        if deger:
            doc.add_paragraph(f"{etiket}: {deger}")
    doc.add_paragraph("Bölme yapay zekâ ile hazırlanmıştır; alt yükleniciye vermeden önce şartnamenin aslıyla karşılaştırın.")

    def bolum(baslik: str, maddeler: List[Dict[str, Any]]) -> None:
        if not maddeler:
            return
        doc.add_heading(f"{baslik} ({len(maddeler)})", level=2)
        yol = None
        for m in maddeler:
            yeni = " › ".join(x for x in (m["bolum"], m["baslik"]) if x)
            if yeni and yeni != yol:
                doc.add_heading(yeni, level=3)
            yol = yeni
            a = atama[m["id"]]
            p = doc.add_paragraph()
            p.add_run(f"{_yer(m)}  ").bold = True
            p.add_run(m["metin"])
            diger = [adlar[x] for x in ([a["grup"]] if a["grup"] not in (gid, GENEL) else []) + a["ilgili"] if x != gid]
            if diger:
                doc.add_paragraph().add_run(f"Birlikte yürütülecek alt sistemler: {', '.join(diger)}").italic = True
            if a["belirsiz"]:
                doc.add_paragraph().add_run("Kontrol edin: bu madde bir alt sisteme atanamadı.").italic = True

    kendi = [m for m in belge["maddeler"] if atama[m["id"]]["grup"] == gid]
    ortak = [m for m in belge["maddeler"] if gid in atama[m["id"]]["ilgili"]]
    genel = [m for m in belge["maddeler"] if atama[m["id"]]["grup"] == GENEL] if gid != GENEL else []
    bolum("Bu alt sistemin maddeleri", kendi)
    bolum("Başka alt sistemde olup bu işi de ilgilendiren maddeler", ortak)
    bolum("Herkesi bağlayan genel hükümler", genel)
    kimlikler = {m["id"] for m in kendi + ortak}
    gereksinimler = [x for x in belge["gereksinimler"] if x["madde_id"] in kimlikler]
    if gereksinimler:
        doc.add_heading(f"Gereksinimler ({len(gereksinimler)})", level=2)
        _gereksinim_tablosu(doc, belge, gereksinimler)
    if belge["islenen_sayisi"] < belge["madde_sayisi"]:
        doc.add_paragraph("DİKKAT: Şartnamenin gereksinim listesi henüz tamamlanmadı; bu paketteki liste eksik olabilir.").runs[0].bold = True
    return _kaydet(doc)
