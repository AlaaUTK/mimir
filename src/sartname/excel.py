"""
Basit Excel (.xlsx) yazıcı (src/sartname/excel.py): başlık satırı, süzgeç, sabit başlık, metin kaydırma.
Ek kütüphane gerekmez. Bütün metinler düz metin hücresidir; "=" ile başlayan metin formül olarak çalışmaz.
"""

from __future__ import annotations

import io
import re
import zipfile
from typing import Any, List
from xml.sax.saxutils import escape

from src.sartname.isler import Tablo

_XML = '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>\n'
_NS = 'xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"'
_REL = "http://schemas.openxmlformats.org/officeDocument/2006/relationships"
_GECERSIZ = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]")
_STILLER = (
    f'<styleSheet {_NS}><fonts count="2"><font><sz val="11"/><name val="Calibri"/></font>'
    '<font><b/><color rgb="FFFFFFFF"/><sz val="11"/><name val="Calibri"/></font></fonts>'
    '<fills count="3"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>'
    '<fill><patternFill patternType="solid"><fgColor rgb="FF9D1D32"/></patternFill></fill></fills>'
    '<borders count="1"><border/></borders><cellStyleXfs count="1"><xf/></cellStyleXfs>'
    '<cellXfs count="2"><xf fontId="0" fillId="0" applyAlignment="1"><alignment vertical="top" wrapText="1"/></xf>'
    '<xf fontId="1" fillId="2" applyFont="1" applyFill="1" applyAlignment="1"><alignment vertical="center" wrapText="1"/></xf></cellXfs></styleSheet>'
)


def _sutun(i: int) -> str:
    s = ""
    i += 1
    while i:
        i, k = divmod(i - 1, 26)
        s = chr(65 + k) + s
    return s


def _hucre(satir: int, sutun: int, deger: Any, stil: int) -> str:
    yer = f'{_sutun(sutun)}{satir}'
    if isinstance(deger, (int, float)) and not isinstance(deger, bool):
        return f'<c r="{yer}" s="{stil}"><v>{deger}</v></c>'
    metin = escape(_GECERSIZ.sub("", str(deger if deger is not None else ""))[:32000])
    return f'<c r="{yer}" s="{stil}" t="inlineStr"><is><t xml:space="preserve">{metin}</t></is></c>' if metin else f'<c r="{yer}" s="{stil}"/>'


def _sayfa(basliklar: List[Any], satirlar: List[List[Any]]) -> str:
    son = f"{_sutun(len(basliklar) - 1)}{len(satirlar) + 1}"
    sutunlar = "".join(f'<col min="{i}" max="{i}" width="{g}" customWidth="1"/>' for i, (_, g) in enumerate(basliklar, 1))
    veri = [f'<row r="1">{"".join(_hucre(1, j, ad, 1) for j, (ad, _) in enumerate(basliklar))}</row>']
    veri += [f'<row r="{i}">{"".join(_hucre(i, j, d, 0) for j, d in enumerate(s))}</row>' for i, s in enumerate(satirlar, 2)]
    return (f'{_XML}<worksheet {_NS}><sheetViews><sheetView workbookViewId="0"><pane ySplit="1" topLeftCell="A2" '
            f'activePane="bottomLeft" state="frozen"/></sheetView></sheetViews><cols>{sutunlar}</cols>'
            f'<sheetData>{"".join(veri)}</sheetData><autoFilter ref="A1:{son}"/></worksheet>')


def excel_yaz(tablolar: List[Tablo]) -> bytes:
    """tablolar: (sayfa adı, [(başlık, sütun genişliği)], satırlar)"""
    adlar: List[str] = []
    for ad, _, _ in tablolar:
        temel = re.sub(r"[\[\]:*?/\\']", " ", _GECERSIZ.sub("", ad)).strip()[:31] or "Sayfa"
        yeni, n = temel, 2
        while yeni.lower() in (a.lower() for a in adlar):
            yeni, n = f"{temel[:27]} ({n})"[:31], n + 1
        adlar.append(yeni)
    sayilar = range(1, len(tablolar) + 1)
    tampon = io.BytesIO()
    with zipfile.ZipFile(tampon, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("[Content_Types].xml", f'{_XML}<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">'
                   '<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>'
                   '<Default Extension="xml" ContentType="application/xml"/>'
                   '<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>'
                   '<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>'
                   + "".join(f'<Override PartName="/xl/worksheets/sheet{i}.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>' for i in sayilar) + "</Types>")
        z.writestr("_rels/.rels", f'{_XML}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   f'<Relationship Id="rId1" Type="{_REL}/officeDocument" Target="xl/workbook.xml"/></Relationships>')
        z.writestr("xl/workbook.xml", f'{_XML}<workbook {_NS} xmlns:r="{_REL}"><sheets>'
                   + "".join(f'<sheet name="{escape(ad, {chr(34): "&quot;"})}" sheetId="{i}" r:id="rId{i}"/>' for i, ad in enumerate(adlar, 1)) + "</sheets></workbook>")
        z.writestr("xl/_rels/workbook.xml.rels", f'{_XML}<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">'
                   + "".join(f'<Relationship Id="rId{i}" Type="{_REL}/worksheet" Target="worksheets/sheet{i}.xml"/>' for i in sayilar)
                   + f'<Relationship Id="rId{len(tablolar) + 1}" Type="{_REL}/styles" Target="styles.xml"/></Relationships>')
        z.writestr("xl/styles.xml", _XML + _STILLER)
        for i, (_, basliklar, satirlar) in enumerate(tablolar, 1):
            z.writestr(f"xl/worksheets/sheet{i}.xml", _sayfa(basliklar, satirlar))
    return tampon.getvalue()
