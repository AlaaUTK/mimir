"""
Mevzuat PDF çıktıları (src/utils/pdf_exporter.py).

PDF, orijinal dosya yamanmadan, yapılandırılmış madde verisinden `reportlab` ile dizilir (orijinallerin
çoğu web çıktısı olduğu için yazı tipleri eşlenemez):

1. `export_document_pdf`  → değişiklikler işlenmiş güncel tam metin (A4 dikey).
   - Times benzeri Türkçe destekli yazı tipi, iki yana yaslı metin.
   - Bölüm ve madde başlıkları sonraki paragraftan ayrılmaz (sayfa sonunda yalnız kalmaz).
   - Üst bilgi: belge adı + "TASLAKTIR" notu; alt bilgi: "Sayfa x / y".
   - Değişen maddeler sol kenarda kırmızı çizgiyle ve "(Değişik: Taslak, <tarih>)" notuyla,
     yeni eklenen geçici madde "(Ek: Taslak, <tarih>)" notuyla işaretlenir.
2. `export_comparison_pdf` → karşılaştırma cetveli (A4 yatay): Mevcut | Önerilen | Gerekçe.
   - Satırlar fıkra fıkra bölünür; hiçbir satır sayfadan taşmaz (çok uzun fıkra parçalanır).
   - Değişmeyen fıkralar tek satırda özetlenir; değişen sözcükler iki tarafta işaretlenir.

Metne hiçbir şey eklenmez veya metinden bir şey çıkarılmaz; yalnızca biçimlendirilir.
"""

from __future__ import annotations

import difflib
import logging
import re
from datetime import datetime
from html import escape
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Tuple

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import cm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas as rl_canvas
from reportlab.platypus import (
    LongTable,
    Paragraph,
    SimpleDocTemplate,
    Spacer,
    TableStyle,
)

from src.utils.export_paths import save_with_fallback

logger = logging.getLogger(__name__)

PROJECT_ROOT = Path(__file__).resolve().parents[2]
EXPORTS_DIR = PROJECT_ROOT / "data" / "exports"

INK = colors.HexColor("#111111")
MUTED = colors.HexColor("#555555")
VURGU_RENGI = colors.HexColor("#B01C2E")
RULE = colors.HexColor("#BBBBBB")
HEAD_BG = colors.HexColor("#EFEFEF")
DEL_COLOR = "#B01C2E"
ADD_COLOR = "#0B6E2F"

# ----------------------------------------------------------------------------
# Yazı tipleri
# ----------------------------------------------------------------------------
_FONT_CANDIDATES: Sequence[Tuple[str, str, str, str]] = (
    # (normal, kalın, italik, kalın italik)
    ("C:/Windows/Fonts/times.ttf", "C:/Windows/Fonts/timesbd.ttf", "C:/Windows/Fonts/timesi.ttf", "C:/Windows/Fonts/timesbi.ttf"),
    ("/usr/share/fonts/truetype/msttcorefonts/Times_New_Roman.ttf", "/usr/share/fonts/truetype/msttcorefonts/Times_New_Roman_Bold.ttf",
     "/usr/share/fonts/truetype/msttcorefonts/Times_New_Roman_Italic.ttf", "/usr/share/fonts/truetype/msttcorefonts/Times_New_Roman_Bold_Italic.ttf"),
    ("/usr/share/fonts/truetype/liberation/LiberationSerif-Regular.ttf", "/usr/share/fonts/truetype/liberation/LiberationSerif-Bold.ttf",
     "/usr/share/fonts/truetype/liberation/LiberationSerif-Italic.ttf", "/usr/share/fonts/truetype/liberation/LiberationSerif-BoldItalic.ttf"),
    ("/usr/share/fonts/liberation-serif/LiberationSerif-Regular.ttf", "/usr/share/fonts/liberation-serif/LiberationSerif-Bold.ttf",
     "/usr/share/fonts/liberation-serif/LiberationSerif-Italic.ttf", "/usr/share/fonts/liberation-serif/LiberationSerif-BoldItalic.ttf"),
    ("/System/Library/Fonts/Supplemental/Times New Roman.ttf", "/System/Library/Fonts/Supplemental/Times New Roman Bold.ttf",
     "/System/Library/Fonts/Supplemental/Times New Roman Italic.ttf", "/System/Library/Fonts/Supplemental/Times New Roman Bold Italic.ttf"),
    ("/usr/share/fonts/truetype/dejavu/DejaVuSerif.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Bold.ttf",
     "/usr/share/fonts/truetype/dejavu/DejaVuSerif-Italic.ttf", "/usr/share/fonts/truetype/dejavu/DejaVuSerif-BoldItalic.ttf"),
)
FONT = "MevzuatSerif"
_fonts_ready = False


def _register_fonts() -> None:
    """Türkçe karakterleri (ş, ğ, ı, İ) basabilen ilk TrueType aileyi kaydeder."""
    global _fonts_ready
    if _fonts_ready:
        return
    for reg, bold, ital, bold_ital in _FONT_CANDIDATES:
        if not all(Path(p).exists() for p in (reg, bold, ital, bold_ital)):
            continue
        try:
            pdfmetrics.registerFont(TTFont(FONT, reg))
            pdfmetrics.registerFont(TTFont(f"{FONT}-B", bold))
            pdfmetrics.registerFont(TTFont(f"{FONT}-I", ital))
            pdfmetrics.registerFont(TTFont(f"{FONT}-BI", bold_ital))
        except Exception as exc:
            logger.warning("Yazı tipi yüklenemedi, sıradaki deneniyor: %s (%s)", reg, exc)
            continue
        pdfmetrics.registerFontFamily(FONT, normal=FONT, bold=f"{FONT}-B", italic=f"{FONT}-I", boldItalic=f"{FONT}-BI")
        _fonts_ready = True
        return
    raise RuntimeError(
        "PDF için Türkçe destekli yazı tipi bulunamadı (Times New Roman, Liberation Serif veya DejaVu Serif kurulmalı)."
    )


def _styles() -> Dict[str, ParagraphStyle]:
    _register_fonts()
    base = ParagraphStyle("base", fontName=FONT, fontSize=11, leading=14.2, textColor=INK)
    return {
        "title": ParagraphStyle("title", parent=base, fontName=f"{FONT}-B", fontSize=13.5, leading=17,
                                alignment=TA_CENTER, spaceAfter=4),
        "subtitle": ParagraphStyle("subtitle", parent=base, fontName=f"{FONT}-I", fontSize=9.5, leading=12,
                                   alignment=TA_CENTER, textColor=MUTED, spaceAfter=14),
        "bolum": ParagraphStyle("bolum", parent=base, fontName=f"{FONT}-B", alignment=TA_CENTER,
                                spaceBefore=12, spaceAfter=6, keepWithNext=1),
        "baslik": ParagraphStyle("baslik", parent=base, fontName=f"{FONT}-B", spaceBefore=8, spaceAfter=1,
                                 keepWithNext=1),
        "body": ParagraphStyle("body", parent=base, alignment=TA_JUSTIFY, firstLineIndent=0.75 * cm, spaceAfter=3),
        "note": ParagraphStyle("note", parent=base, fontName=f"{FONT}-I", fontSize=8.5, leading=10.5,
                               textColor=VURGU_RENGI, spaceAfter=4),
        # Karşılaştırma cetveli
        "doc_head": ParagraphStyle("doc_head", parent=base, fontName=f"{FONT}-B", alignment=TA_CENTER,
                                   spaceBefore=6, spaceAfter=6),
        "cell": ParagraphStyle("cell", parent=base, fontSize=9, leading=11.4, alignment=TA_LEFT),
        "cell_muted": ParagraphStyle("cell_muted", parent=base, fontName=f"{FONT}-I", fontSize=8.5, leading=10.5,
                                     textColor=MUTED, alignment=TA_LEFT),
        "cell_head": ParagraphStyle("cell_head", parent=base, fontName=f"{FONT}-B", fontSize=9.5, leading=12,
                                    alignment=TA_CENTER),
        "cell_madde": ParagraphStyle("cell_madde", parent=base, fontName=f"{FONT}-B", fontSize=9.5, leading=12,
                                     alignment=TA_LEFT),
    }


# ----------------------------------------------------------------------------
# Ortak yardımcılar
# ----------------------------------------------------------------------------
class _NumberedCanvas(rl_canvas.Canvas):
    """Sayfaları belleğe alıp kayıt sırasında toplam sayfa sayısını ("Sayfa x / y") basar."""

    header_left = ""
    header_right = "TASLAKTIR — resmî metin değildir"

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self._saved_pages: List[Dict[str, Any]] = []

    def showPage(self) -> None:  # noqa: N802 (reportlab API adı)
        self._saved_pages.append(dict(self.__dict__))
        self._startPage()

    def save(self) -> None:
        total = len(self._saved_pages)
        for state in self._saved_pages:
            self.__dict__.update(state)
            self._draw_frame_text(total)
            super().showPage()
        super().save()

    def _draw_frame_text(self, total: int) -> None:
        w, h = self._pagesize
        self.saveState()
        self.setFont(FONT, 8)
        self.setFillColor(MUTED)
        self.drawString(1.8 * cm, h - 1.1 * cm, self.header_left[:110])
        self.setFillColor(VURGU_RENGI)
        self.drawRightString(w - 1.8 * cm, h - 1.1 * cm, self.header_right)
        self.setStrokeColor(RULE)
        self.setLineWidth(0.4)
        self.line(1.8 * cm, h - 1.3 * cm, w - 1.8 * cm, h - 1.3 * cm)
        self.setFillColor(MUTED)
        self.drawCentredString(w / 2, 1.0 * cm, f"Sayfa {self._pageNumber} / {total}")
        self.restoreState()


def _canvas_factory(header_left: str):
    return type("_DocCanvas", (_NumberedCanvas,), {"header_left": header_left})


class _ChangedParagraph(Paragraph):
    """Değişen maddenin paragrafı: sol kenarda kırmızı dikey çizgi (sayfa bölünse de her parçada)."""

    def draw(self) -> None:
        super().draw()
        canv = self.canv
        canv.saveState()
        canv.setStrokeColor(VURGU_RENGI)
        canv.setLineWidth(2)
        x = -0.45 * cm
        canv.line(x, -self.style.spaceAfter, x, self.height)
        canv.restoreState()


_LEADING_HEAD_RE = re.compile(r"^\s*(GEÇİCİ\s+|EK\s+)?MADDE\s+[\w/]+\s*[-–—]\s*", re.IGNORECASE)
_FIKRA_RE = re.compile(r"^\s*\((\d+)\)")


def _clean_lines(text: str) -> List[str]:
    """Madde metnini satırlara böler; metnin başındaki 'MADDE n –' tekrarını atar."""
    lines = [ln.strip() for ln in str(text or "").replace("\r\n", "\n").split("\n")]
    lines = [ln for ln in lines if ln]
    if lines:
        lines[0] = _LEADING_HEAD_RE.sub("", lines[0], count=1).strip()
        if not lines[0]:
            lines = lines[1:]
    return lines


def _esc(text: str) -> str:
    return escape(str(text or ""), quote=False)


def _madde_label(madde_no: str, is_transitional: bool) -> str:
    """'Madde 3' → 'MADDE 3', 'Geçici Madde 1' → 'GEÇİCİ MADDE 1' (Türkçe büyük harf)."""
    label = str(madde_no or "").strip() or ("Geçici Madde" if is_transitional else "Madde")
    return label.replace("i", "İ").replace("ı", "I").upper()


def _target(output_dir: Optional[Path], filename: str) -> Path:
    target_dir = Path(output_dir) if output_dir else EXPORTS_DIR
    target_dir.mkdir(parents=True, exist_ok=True)
    return target_dir / filename


def _build(story: List[Any], output_file: Path, pagesize: Tuple[float, float], header_left: str, title: str) -> Path:
    def _write(path: str) -> None:
        doc = SimpleDocTemplate(
            path,
            pagesize=pagesize,
            leftMargin=2.2 * cm,
            rightMargin=1.8 * cm,
            topMargin=1.8 * cm,
            bottomMargin=1.6 * cm,
            title=title,
            author="Mimir",
            subject="Mevzuat değişiklik taslağı",
        )
        doc.build(list(story), canvasmaker=_canvas_factory(header_left))

    return save_with_fallback(_write, output_file)


def _articles(doc_preview: Dict[str, Any]) -> List[Dict[str, Any]]:
    return list(doc_preview.get("articles") or doc_preview.get("maddeler") or [])


def _is_transitional(art: Dict[str, Any]) -> bool:
    return bool(art.get("is_transitional") or art.get("is_new_transitional"))


def _change_note(art: Dict[str, Any], today: str) -> str:
    pending = art.get("decision") == "TASLAK_ACIK"
    kind = "Ek" if _is_transitional(art) and not str(art.get("original_text") or "").strip() else "Değişik"
    suffix = " — onay bekliyor" if pending else ""
    return f"({kind}: Taslak{suffix}, {today})"


# ----------------------------------------------------------------------------
# 1) Güncel tam metin
# ----------------------------------------------------------------------------
def export_document_pdf(
    doc_preview: Dict[str, Any],
    output_filename: Optional[str] = None,
    output_dir: Optional[Path] = None,
) -> Optional[str]:
    """Değişiklikler işlenmiş belgenin tamamını resmî mevzuat düzeninde PDF olarak dizer."""
    articles = _articles(doc_preview)
    if not articles:
        return None
    st = _styles()
    today = datetime.now().strftime("%d.%m.%Y")
    mev_id = str(doc_preview.get("mevzuat_id") or "mevzuat")
    mevzuat_adi = str(doc_preview.get("mevzuat_adi") or "İlgili Mevzuat")
    modified = sum(1 for a in articles if a.get("is_modified"))

    story: List[Any] = [
        Paragraph(_esc(mevzuat_adi.replace("i", "İ").replace("ı", "I").upper()), st["title"]),
        Paragraph(
            _esc(
                f"Değişiklik taslağı işlenmiş güncel metin — {today} — değişen hüküm sayısı: {modified}. "
                "Değişen hükümler sol kenarda kırmızı çizgiyle işaretlenmiştir."
            ),
            st["subtitle"],
        ),
    ]

    last_bolum = ""
    for art in articles:
        bolum = str(art.get("bolum") or "").strip()
        transitional = _is_transitional(art)
        if transitional and art.get("is_new_transitional") and not bolum:
            bolum = "GEÇİCİ HÜKÜMLER"
        if bolum and bolum != last_bolum:
            last_bolum = bolum
            story.append(Paragraph(_esc(bolum.replace("i", "İ").replace("ı", "I").upper()), st["bolum"]))

        changed = bool(art.get("is_modified"))
        para_cls = _ChangedParagraph if changed else Paragraph
        baslik = str(art.get("madde_basligi") or "").strip()
        if baslik:
            story.append(para_cls(_esc(baslik), st["baslik"]))
        lines = _clean_lines(str(art.get("tam_metin") or ""))
        label = _madde_label(str(art.get("madde_no") or ""), transitional)
        if not lines:
            lines = ["(Mülga)"]
        for idx, line in enumerate(lines):
            text = _esc(line)
            if idx == 0:
                text = f"<b>{_esc(label)} –</b> {text}"
            story.append(para_cls(text, st["body"]))
        if changed:
            story.append(Paragraph(_esc(_change_note(art, today)), st["note"]))

    slug = mev_id.split(":")[-1]
    output_file = _target(output_dir, output_filename or f"guncel_metin_{slug}.pdf")
    saved = _build(story, output_file, A4, mevzuat_adi, f"{mevzuat_adi} — güncel metin (taslak)")
    return str(saved)


# ----------------------------------------------------------------------------
# 2) Karşılaştırma cetveli
# ----------------------------------------------------------------------------
_CHUNK_CHARS = 1400  # yatay A4'te ~9 pt metinle bir hücrenin sayfayı aşmadığı güvenli sınır


def _units(text: str) -> List[Tuple[str, str]]:
    """Metni fıkralara ayırır: [(etiket, metin)]. '(n)' ile başlamayan satırlar önceki fıkraya eklenir."""
    units: List[Tuple[str, List[str]]] = []
    for line in _clean_lines(text):
        m = _FIKRA_RE.match(line)
        if m or not units:
            units.append((m.group(1) if m else "", [line]))
        else:
            units[-1][1].append(line)
    return [(label, "\n".join(parts)) for label, parts in units]


def _align(old: List[Tuple[str, str]], new: List[Tuple[str, str]]) -> List[Tuple[str, str]]:
    """Eski ve yeni fıkraları sırayla eşler (eklenen/silinen fıkralar boş karşılıkla)."""
    pairs: List[Tuple[str, str]] = []
    sm = difflib.SequenceMatcher(a=[t for _, t in old], b=[t for _, t in new], autojunk=False)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        a_part = [t for _, t in old[i1:i2]]
        b_part = [t for _, t in new[j1:j2]]
        if tag == "equal":
            pairs.extend(zip(a_part, b_part))
            continue
        n = max(len(a_part), len(b_part))
        for k in range(n):
            pairs.append((a_part[k] if k < len(a_part) else "", b_part[k] if k < len(b_part) else ""))
    return pairs


def _tokens(text: str) -> List[str]:
    return re.findall(r"\s+|[^\s]+", text)


def _marked(old: str, new: str) -> Tuple[str, str]:
    """Sözcük düzeyinde fark: silinenler solda üstü çizili kırmızı, eklenenler sağda altı çizili yeşil."""
    a, b = _tokens(old), _tokens(new)
    sm = difflib.SequenceMatcher(a=a, b=b, autojunk=False)
    left: List[str] = []
    right: List[str] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        a_txt, b_txt = _esc("".join(a[i1:i2])), _esc("".join(b[j1:j2]))
        if tag == "equal":
            left.append(a_txt)
            right.append(b_txt)
            continue
        if a_txt.strip():
            left.append(f'<font color="{DEL_COLOR}"><strike>{a_txt}</strike></font>')
        else:
            left.append(a_txt)
        if b_txt.strip():
            right.append(f'<font color="{ADD_COLOR}"><u>{b_txt}</u></font>')
        else:
            right.append(b_txt)
    return "".join(left).replace("\n", "<br/>"), "".join(right).replace("\n", "<br/>")


def _segments(text: str) -> List[str]:
    """Metni cümle/satır parçalarına böler (parçalar art arda eklenince metin geri elde edilir)."""
    return re.findall(r"\S.*?(?:[.;:](?=\s)|$)\s*", text, flags=re.M) or [text]


def _word_cut(text: str) -> List[str]:
    """Tek bir cümle bile sınırı aşıyorsa sözcük sınırından keser."""
    out: List[str] = []
    while len(text) > _CHUNK_CHARS:
        cut = text.rfind(" ", 0, _CHUNK_CHARS)
        cut = cut if cut > 0 else _CHUNK_CHARS
        out.append(text[:cut])
        text = text[cut:].lstrip()
    if text:
        out.append(text)
    return out


def _segment_pairs(old: str, new: str) -> List[Tuple[str, str]]:
    """Eski ve yeni fıkrayı cümle cümle eşler; değişen cümle blokları tek çift olur."""
    a, b = _segments(old), _segments(new)
    sm = difflib.SequenceMatcher(a=[x.strip() for x in a], b=[x.strip() for x in b], autojunk=False)
    pairs: List[Tuple[str, str]] = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            pairs.extend(zip(a[i1:i2], b[j1:j2]))
            continue
        o, w = "".join(a[i1:i2]), "".join(b[j1:j2])
        if max(len(o), len(w)) <= _CHUNK_CHARS:
            pairs.append((o, w))
            continue
        # Büyük değişiklik bloğu: cümleleri sırayla eşle, yine de taşan tek cümleyi sözcükten kes
        olds = [p for seg in a[i1:i2] for p in _word_cut(seg)]
        news = [p for seg in b[j1:j2] for p in _word_cut(seg)]
        for k in range(max(len(olds), len(news))):
            pairs.append((olds[k] if k < len(olds) else "", news[k] if k < len(news) else ""))
    return pairs


def _pair_rows(old: str, new: str, st: Dict[str, ParagraphStyle]) -> List[Tuple[Any, Any]]:
    """Bir fıkra çiftinin hücreleri; uzunsa cümle sınırından birden fazla satıra bölünür (işaretleme korunur)."""
    if not old.strip():
        chunks = _word_cut(new) if len(new) > _CHUNK_CHARS else [new]
        return [
            (Paragraph("<i>(Yeni fıkra)</i>" if k == 0 else "", st["cell_muted"]),
             Paragraph(f'<font color="{ADD_COLOR}"><u>{_esc(c).replace(chr(10), "<br/>")}</u></font>', st["cell"]))
            for k, c in enumerate(chunks)
        ]
    if not new.strip():
        chunks = _word_cut(old) if len(old) > _CHUNK_CHARS else [old]
        return [
            (Paragraph(f'<font color="{DEL_COLOR}"><strike>{_esc(c).replace(chr(10), "<br/>")}</strike></font>', st["cell"]),
             Paragraph("<i>(Fıkra çıkarıldı)</i>" if k == 0 else "", st["cell_muted"]))
            for k, c in enumerate(chunks)
        ]
    if max(len(old), len(new)) <= _CHUNK_CHARS:
        left, right = _marked(old, new)
        return [(Paragraph(left, st["cell"]), Paragraph(right, st["cell"]))]
    # Uzun fıkra: cümle çiftlerini sınırı aşmayacak gruplara topla
    groups: List[Tuple[str, str]] = []
    cur_o, cur_w = "", ""
    for o, w in _segment_pairs(old, new):
        if (cur_o or cur_w) and max(len(cur_o) + len(o), len(cur_w) + len(w)) > _CHUNK_CHARS:
            groups.append((cur_o, cur_w))
            cur_o, cur_w = "", ""
        cur_o += o
        cur_w += w
    if cur_o or cur_w:
        groups.append((cur_o, cur_w))
    rows: List[Tuple[Any, Any]] = []
    for k, (o, w) in enumerate(groups):
        left, right = _marked(o.strip(), w.strip())
        cont = "<i>(devamı)</i> " if k else ""
        rows.append((Paragraph(cont + left, st["cell"]), Paragraph(cont + right, st["cell"])))
    return rows


def _fikra_range(texts: List[str]) -> str:
    labels = [m.group(1) for m in (_FIKRA_RE.match(t) for t in texts) if m]
    if not labels:
        return f"{len(texts)} paragraf değişmedi."
    if len(labels) == 1:
        return f"({labels[0]}) numaralı fıkra değişmedi."
    return f"({labels[0]})–({labels[-1]}) numaralı fıkralar değişmedi." if len(labels) > 2 else f"({labels[0]}) ve ({labels[1]}) numaralı fıkralar değişmedi."


def export_comparison_pdf(
    doc_previews: Sequence[Dict[str, Any]],
    output_filename: Optional[str] = None,
    output_dir: Optional[Path] = None,
    title: str = "Karşılaştırma Cetveli",
) -> Optional[str]:
    """
    Değişen maddeler için yatay A4 karşılaştırma cetveli: Mevcut Metin | Önerilen Metin | Gerekçe.
    `doc_previews` birden çok belge içerebilir; her belge ayrı başlıkla sıralanır.
    """
    st = _styles()
    page = landscape(A4)
    usable = page[0] - 2.2 * cm - 1.8 * cm
    col_w = [usable * 0.38, usable * 0.38, usable * 0.24]
    today = datetime.now().strftime("%d.%m.%Y")

    story: List[Any] = [
        Paragraph(_esc(title.replace("i", "İ").replace("ı", "I").upper()), st["title"]),
        Paragraph(
            _esc(
                f"Hazırlanma tarihi: {today}. Solda üstü çizili kırmızı sözcükler çıkarılan, "
                "sağda altı çizili yeşil sözcükler eklenen ifadelerdir."
            ),
            st["subtitle"],
        ),
    ]
    any_row = False
    for preview in doc_previews:
        changed = [a for a in _articles(preview) if a.get("is_modified")]
        if not changed:
            continue
        mevzuat_adi = str(preview.get("mevzuat_adi") or "İlgili Mevzuat")
        rows: List[List[Any]] = [[
            Paragraph("Mevcut Metin", st["cell_head"]),
            Paragraph("Önerilen Metin", st["cell_head"]),
            Paragraph("Gerekçe", st["cell_head"]),
        ]]
        style_cmds: List[Tuple[Any, ...]] = [
            ("BACKGROUND", (0, 0), (-1, 0), HEAD_BG),
            ("GRID", (0, 0), (-1, -1), 0.4, RULE),
            ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ("LEFTPADDING", (0, 0), (-1, -1), 5),
            ("RIGHTPADDING", (0, 0), (-1, -1), 5),
            ("TOPPADDING", (0, 0), (-1, -1), 4),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ]
        for art in changed:
            transitional = _is_transitional(art)
            label = _madde_label(str(art.get("madde_no") or ""), transitional)
            baslik = str(art.get("madde_basligi") or "").strip()
            head = f"{label}" + (f" — {baslik}" if baslik else "")
            if art.get("decision") == "TASLAK_ACIK":
                head += "  (onay bekliyor)"
            r = len(rows)
            rows.append([Paragraph(_esc(head), st["cell_madde"]), "", ""])
            style_cmds += [("SPAN", (0, r), (-1, r)), ("BACKGROUND", (0, r), (-1, r), colors.HexColor("#F7F7F7"))]

            gerekce = str(art.get("rationale") or "").strip() or "—"
            first_row = True
            pending_same: List[str] = []

            def flush_same() -> None:
                nonlocal first_row
                if not pending_same:
                    return
                rr = len(rows)
                rows.append([Paragraph(_esc(_fikra_range(pending_same)), st["cell_muted"]), "",
                             Paragraph(_esc(gerekce), st["cell"]) if first_row else ""])
                style_cmds.append(("SPAN", (0, rr), (1, rr)))
                first_row = False
                pending_same.clear()

            for old, new in _align(_units(str(art.get("original_text") or "")), _units(str(art.get("tam_metin") or ""))):
                if old == new:
                    pending_same.append(old)
                    continue
                flush_same()
                for cell_old, cell_new in _pair_rows(old, new, st):
                    rows.append([cell_old, cell_new, Paragraph(_esc(gerekce), st["cell"]) if first_row else ""])
                    first_row = False
            flush_same()
            any_row = True

        story.append(Paragraph(_esc(mevzuat_adi), st["doc_head"]))
        table = LongTable(rows, colWidths=col_w, repeatRows=1)
        table.setStyle(TableStyle(style_cmds))
        story.append(table)
        story.append(Spacer(1, 10))

    if not any_row:
        return None
    output_file = _target(output_dir, output_filename or "karsilastirma_cetveli.pdf")
    saved = _build(story, output_file, page, title, title)
    return str(saved)
