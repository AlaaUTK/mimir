"""Dilekçenin Word ve PDF çıktısı (src/dilekce/cikti.py). Kişisel bilgiler metne yalnızca burada eklenir."""

from __future__ import annotations

import io
from datetime import date
from typing import Any, Dict, List

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml.ns import qn
from docx.shared import Cm, Pt
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.platypus import KeepTogether, Paragraph, SimpleDocTemplate, Spacer

from src.utils.pdf_exporter import _esc, _styles

BILGI_ALANLARI = (
    ("ad_soyad", "Ad soyad"), ("ogrenci_no", "Öğrenci no"), ("duzey", "Öğrenim düzeyi"), ("program", "Fakülte / bölüm"), ("sinif", "Sınıf"),
    ("telefon", "Telefon"), ("eposta", "E-posta"), ("adres", "Adres"),
)


def _buyuk(metin: str) -> str:
    return metin.replace("i", "İ").replace("ı", "I").upper()


def _parcalar(d: Dict[str, Any], bilgi: Dict[str, str]) -> Dict[str, Any]:
    return {
        "tarih": f"{date.today():%d.%m.%Y}",
        "makam": _buyuk(d["makam"]),
        "konu": d["konu"],
        "paragraflar": [p.strip() for p in d["metin"].split("\n") if p.strip()],
        "ad": bilgi.get("ad_soyad") or "[Ad Soyad]",
        "satirlar": [f"{ad}: {bilgi[k]}" for k, ad in BILGI_ALANLARI if k != "ad_soyad" and bilgi.get(k)] or ["Öğrenci no: ....................", "Telefon: ...................."],
        "ekler": [f"{i}. {e}" for i, e in enumerate(d.get("ekler") or [], 1)],
    }


def word(d: Dict[str, Any], bilgi: Dict[str, str]) -> bytes:
    p = _parcalar(d, bilgi)
    doc = Document()
    bolum = doc.sections[0]
    bolum.page_width, bolum.page_height = Cm(21), Cm(29.7)
    bolum.left_margin = bolum.right_margin = bolum.top_margin = bolum.bottom_margin = Cm(2.5)
    stil = doc.styles["Normal"]
    stil.font.name, stil.font.size = "Times New Roman", Pt(12)
    stil.element.rPr.rFonts.set(qn("w:eastAsia"), "Times New Roman")
    stil.paragraph_format.space_after = Pt(0)

    def satir(metin: str, hiza: Any = None, kalin: bool = False, once: float = 0, sonra: float = 0, girinti: float = 0) -> Any:
        par = doc.add_paragraph()
        par.add_run(metin).bold = kalin
        if hiza is not None:
            par.alignment = hiza
        par.paragraph_format.space_before, par.paragraph_format.space_after = Pt(once), Pt(sonra)
        if girinti:
            par.paragraph_format.first_line_indent = Cm(girinti)
        return par

    satir(p["tarih"], WD_ALIGN_PARAGRAPH.RIGHT, sonra=30)
    satir(p["makam"], WD_ALIGN_PARAGRAPH.CENTER, kalin=True, sonra=18)
    konu = satir("Konu: ", kalin=True, sonra=12)
    konu.add_run(p["konu"])
    for x in p["paragraflar"]:
        par = satir(x, WD_ALIGN_PARAGRAPH.JUSTIFY, sonra=8, girinti=1.25)
        par.paragraph_format.line_spacing = 1.15
    for x, once in ((p["ad"], 28), ("(İmza)", 2)):
        satir(x, WD_ALIGN_PARAGRAPH.RIGHT, once=once)
    for i, x in enumerate(p["satirlar"]):
        satir(x, once=24 if i == 0 else 2)
    if p["ekler"]:
        satir("Ekler:", kalin=True, once=16)
        for x in p["ekler"]:
            satir(x, once=2)
    doc.core_properties.title, doc.core_properties.author = d["konu"], bilgi.get("ad_soyad", "")
    tampon = io.BytesIO()
    doc.save(tampon)
    return tampon.getvalue()


def pdf(d: Dict[str, Any], bilgi: Dict[str, str]) -> bytes:
    p = _parcalar(d, bilgi)
    s = _styles()
    govde = ParagraphStyle("dilekce", parent=s["body"], fontSize=12, leading=17, firstLineIndent=1.25 * cm, spaceAfter=8)
    duz = ParagraphStyle("dilekce_duz", parent=govde, firstLineIndent=0, spaceAfter=2, alignment=0)
    sag = ParagraphStyle("dilekce_sag", parent=duz, alignment=TA_RIGHT)
    makam = ParagraphStyle("dilekce_makam", parent=s["title"], fontSize=12.5, spaceAfter=18)
    akis: List[Any] = [
        Paragraph(p["tarih"], sag), Spacer(1, 1 * cm), Paragraph(_esc(p["makam"]), makam),
        Paragraph(f"<b>Konu:</b> {_esc(p['konu'])}", duz), Spacer(1, 0.35 * cm),
        *(Paragraph(_esc(x), govde) for x in p["paragraflar"]),
        KeepTogether([Spacer(1, 0.9 * cm), Paragraph(_esc(p["ad"]), sag), Paragraph("(İmza)", sag), Spacer(1, 0.7 * cm),
                      *(Paragraph(_esc(x), duz) for x in p["satirlar"])]),
    ]
    if p["ekler"]:
        akis.append(KeepTogether([Spacer(1, 0.5 * cm), Paragraph("<b>Ekler:</b>", duz), *(Paragraph(_esc(x), duz) for x in p["ekler"])]))
    tampon = io.BytesIO()
    SimpleDocTemplate(tampon, pagesize=A4, leftMargin=2.5 * cm, rightMargin=2.5 * cm, topMargin=2.5 * cm, bottomMargin=2.2 * cm,
                      title=d["konu"], author=bilgi.get("ad_soyad", "")).build(akis)
    return tampon.getvalue()
