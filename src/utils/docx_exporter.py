"""
Word (.docx) çıktıları (src/utils/docx_exporter.py).

- `export_consolidated_package_docx`: onaylanan bütün maddelerin değişiklik paketi; Senato ve
  mevzuat komisyonlarına sunulan resmi standartta 3 sütunlu karşılaştırma cetveli:
  - 1. Sütun: YÜRÜRLÜKTEKİ METİN
  - 2. Sütun: TASLAK / DEĞİŞİKLİK TEKLİFİ
  - 3. Sütun: GEREKÇE VE DOMİNO ETKİ ANALİZİ
"""

from __future__ import annotations

from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Optional

from docx import Document
from docx.enum.section import WD_ORIENT
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor

from src.utils.export_paths import save_with_fallback


def _set_cell_background(cell: Any, fill_hex: str) -> None:
    """Tablo hücresinin arka plan rengini (HEX) ayarlar."""
    tc_pr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill_hex)
    tc_pr.append(shd)


def _set_cell_margins(
    cell: Any, top: int = 120, bottom: int = 120, left: int = 150, right: int = 150
) -> None:
    """Tablo hücresi iç boşluklarını (twips cinsinden) ayarlar."""
    tc_pr = cell._tc.get_or_add_tcPr()
    tc_mar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tc_mar.append(node)
    tc_pr.append(tc_mar)


def export_consolidated_package_docx(
    package_items: list[Dict[str, Any]],
    output_filename: str = "birlesik_mevzuat_degisiklik_paketi.docx",
    output_dir: Optional[Path] = None,
    notes: Optional[list[Dict[str, Any]]] = None,
) -> str:
    """
    Ana madde ve etkilenen alt maddelerin tüm kararlarını (ONAYLANDI veya
    DEĞİŞİKLİK ÖNERİSİ ONAYLANMADI) tek bir birleşik Word (.docx) belgesinde toplar.
    notes: son kontrolde "Değişiklik paketine ekle" denen bulgular; tablodan sonra
    "SON KONTROL NOTLARI" başlığıyla yazılır.
    """
    project_root = Path(__file__).resolve().parents[2]
    # Çok kullanıcılı modda her kullanıcının çıktıları kendi klasörüne yazılır (output_dir)
    exports_dir = Path(output_dir) if output_dir else project_root / "data" / "exports"
    exports_dir.mkdir(parents=True, exist_ok=True)
    output_file = exports_dir / output_filename

    doc = Document()

    section = doc.sections[0]
    section.orientation = WD_ORIENT.LANDSCAPE
    new_width, new_height = section.page_height, section.page_width
    section.page_width = new_width
    section.page_height = new_height
    section.top_margin = Inches(0.6)
    section.bottom_margin = Inches(0.6)
    section.left_margin = Inches(0.6)
    section.right_margin = Inches(0.6)

    normal_style = doc.styles["Normal"]
    normal_style.font.name = "Calibri"
    normal_style.font.size = Pt(10.5)

    title_p = doc.add_paragraph()
    title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title_run = title_p.add_run(
        "MEVZUAT ETKİ ANALİZİ VE DÜZENLEME ASİSTANI\n"
        "BİRLEŞİK MEVZUAT DEĞİŞİKLİK VE ALT NORM İNTİBAK CETVELİ"
    )
    title_run.bold = True
    title_run.font.size = Pt(14)
    title_run.font.color.rgb = RGBColor(0x1B, 0x36, 0x5D)

    timestamp_str = datetime.now().strftime("%d.%m.%Y %H:%M")
    approved_count = sum(1 for x in package_items if x.get("decision") == "ONAYLANDI")
    rejected_count = sum(1 for x in package_items if x.get("decision") == "ONAYLANMADI")

    meta_p = doc.add_paragraph()
    meta_r1 = meta_p.add_run("Belge Oluşturulma Tarihi : ")
    meta_r1.bold = True
    meta_p.add_run(f"{timestamp_str}\n")

    meta_r2 = meta_p.add_run("Kapsam ve Karar Özeti    : ")
    meta_r2.bold = True
    meta_p.add_run(
        f"Toplam {len(package_items)} Madde İncelendi "
        f"({approved_count} Madde Değişikliği Onaylandı, {rejected_count} Maddede Değişiklik Önerisi Onaylanmadı / Orijinal Bırakıldı)"
    )

    table = doc.add_table(rows=1, cols=3)
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER

    headers = [
        "1. SÜTUN: İLGİLİ MEVZUAT VE YÜRÜRLÜKTEKİ ORİJİNAL METİN",
        "2. SÜTUN: KARAR DURUMU VE YENİ TASLAK / DEĞİŞİKLİK METNİ",
        "3. SÜTUN: DEĞİŞİKLİK GEREKÇESİ VE KOMİSYON KAYDI",
    ]
    header_row = table.rows[0]
    for idx, h_text in enumerate(headers):
        cell = header_row.cells[idx]
        _set_cell_background(cell, "1B365D")
        _set_cell_margins(cell, top=140, bottom=140, left=150, right=150)
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        r = p.add_run(h_text)
        r.bold = True
        r.font.size = Pt(10.5)
        r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)

    for idx, item in enumerate(package_items, start=1):
        row = table.add_row()
        for c_i in range(3):
            _set_cell_margins(row.cells[c_i], top=140, bottom=140, left=150, right=150)

        role_tag = (
            "ANA MADDE DÜZENLEMESİ" if item.get("is_primary")
            else "SON KONTROLDE DÜZENLENEN MADDE" if item.get("iliski_tipi") == "SON_KONTROL"
            else "EŞ MADDE DÜZENLEMESİ (ana maddeyle aynı değişiklik)" if item.get("iliski_tipi") == "ES_MADDE"
            else f"ETKİLENEN ALT MADDE ({item.get('iliski_tipi', 'DAYANAK_ALIR')})"
        )
        mevzuat_adi = str(item.get("mevzuat_adi") or "")
        madde_no = str(item.get("madde_no") or "")
        madde_basligi = str(item.get("madde_basligi") or "")
        madde_id = str(item.get("madde_id") or "")
        orig_text = str(item.get("original_text") or "").strip()
        prop_text = str(item.get("proposed_text") or "").strip()
        rationale = str(item.get("rationale") or "").strip()
        decision = str(item.get("decision") or "ONAYLANDI")

        # 1. Sütun
        c1 = row.cells[0]
        p1 = c1.paragraphs[0]
        r1_role = p1.add_run(f"[{idx}] {role_tag}\n")
        r1_role.bold = True
        r1_role.font.color.rgb = RGBColor(0x1B, 0x36, 0x5D)
        r1_title = p1.add_run(f"{mevzuat_adi}\n{madde_no} – {madde_basligi} ({madde_id})\n\n")
        r1_title.bold = True
        p1.add_run(orig_text)

        # 2. Sütun
        c2 = row.cells[1]
        p2 = c2.paragraphs[0]
        if decision == "ONAYLANDI":
            _set_cell_background(c2, "F4F9F5")
            r2_badge = p2.add_run("KARAR: DEĞİŞİKLİK ONAYLANDI\n\n")
            r2_badge.bold = True
            r2_badge.font.color.rgb = RGBColor(0x15, 0x80, 0x3D)
            r2_body = p2.add_run(prop_text)
            r2_body.font.color.rgb = RGBColor(0x0F, 0x3D, 0x1E)
        else:
            _set_cell_background(c2, "FEF2F2")
            r2_badge = p2.add_run("KARAR: DEĞİŞİKLİK ÖNERİSİ ONAYLANMADI (ORİJİNAL METİN KORUNDU)\n\n")
            r2_badge.bold = True
            r2_badge.font.color.rgb = RGBColor(0xB9, 0x1C, 0x1C)
            r2_note = p2.add_run(
                "Bu madde için hazırlanan uyumlaştırma/değişiklik önerisi onaylanmamış olup "
                "maddenin yürürlükteki orijinal halinin korunmasına karar verilmiştir.\n\n"
                f"(Onaylanmayan Taslak Önerisi: {prop_text})"
            )
            r2_note.font.color.rgb = RGBColor(0x47, 0x55, 0x69)

        # 3. Sütun
        c3 = row.cells[2]
        p3 = c3.paragraphs[0]
        if decision == "ONAYLANDI":
            r3_h = p3.add_run("DEĞİŞİKLİK / İNTİBAK GEREKÇESİ:\n")
            r3_h.bold = True
            r3_h.font.color.rgb = RGBColor(0x1B, 0x36, 0x5D)
            p3.add_run(rationale or "Üst norm düzenlemesi ile uyum sağlanmıştır.")
            if item.get("son_kontrol"):
                r3_sk = p3.add_run("\n\nSON KONTROL DÜZELTMESİ:\n")
                r3_sk.bold = True
                r3_sk.font.color.rgb = RGBColor(0x1B, 0x36, 0x5D)
                p3.add_run(
                    "Bu metin son kontrolde bulunan şu konu üzerine yeniden düzenlenmiştir: "
                    + (str(item.get("son_kontrol_gerekce") or "").strip() or "—")
                )
        else:
            r3_h = p3.add_run("RET / ORİJİNAL BIRAKMA KAYDI:\n")
            r3_h.bold = True
            r3_h.font.color.rgb = RGBColor(0xB9, 0x1C, 0x1C)
            p3.add_run(
                "Değişiklik önerisi onaylanmadı. İlgili alt maddenin mevcut haliyle yürürlükte "
                "kalması uygun görülmüştür."
            )

    if notes:
        _add_review_notes(doc, notes)

    return str(save_with_fallback(doc.save, output_file))  # dosya Word'de açıksa farklı adla kaydedilir


REVIEW_NOTE_SOURCE = {
    "tutarlilik": "Değişen maddelerin birbiriyle tutarlılığı",
    "ilgili": "Atıfı olmayan ama ilgili madde",
    "bagli": "Bağlı madde",
    "atif": "Bozuk fıkra / bent atfı",
}


def _add_review_notes(doc: Any, notes: list[Dict[str, Any]]) -> None:
    """Son kontrol notları: maddeyi değiştirmeyen, ama komisyonun bilgisine sunulan bulgular."""
    head = doc.add_paragraph()
    head.paragraph_format.space_before = Pt(14)
    hr = head.add_run("SON KONTROL NOTLARI (değişiklik yapılmadı, gözden geçirilmesi önerilir)")
    hr.bold = True
    hr.font.size = Pt(12)
    hr.font.color.rgb = RGBColor(0x1B, 0x36, 0x5D)
    doc.add_paragraph(
        "Aşağıdaki konular otomatik son kontrolde bulunmuş ve kullanıcı tarafından değişiklik paketine not "
        "olarak eklenmiştir. İlgili maddelerin metni bu pakette değiştirilmemiştir."
    )
    table = doc.add_table(rows=1, cols=3)
    table.style = "Table Grid"
    table.alignment = WD_TABLE_ALIGNMENT.CENTER
    for idx, h_text in enumerate(["İLGİLİ MADDE(LER)", "BULGU", "KAYNAK"]):
        cell = table.rows[0].cells[idx]
        _set_cell_background(cell, "1B365D")
        _set_cell_margins(cell, top=120, bottom=120, left=150, right=150)
        r = cell.paragraphs[0].add_run(h_text)
        r.bold = True
        r.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
    for n_i, note in enumerate(notes, start=1):
        row = table.add_row()
        for c_i in range(3):
            _set_cell_margins(row.cells[c_i], top=120, bottom=120, left=150, right=150)
        r1 = row.cells[0].paragraphs[0].add_run(f"[N{n_i}] {str(note.get('etiket') or '—')}")
        r1.bold = True
        row.cells[1].paragraphs[0].add_run(str(note.get("aciklama") or ""))
        row.cells[2].paragraphs[0].add_run(
            REVIEW_NOTE_SOURCE.get(str(note.get("kaynak") or ""), "Son kontrol")
            + (f"\n{note['tarih']}" if note.get("tarih") else "")
        )


def export_full_modified_document_docx(
    doc_preview: Dict[str, Any],
    output_filename: Optional[str] = None,
    output_dir: Optional[Path] = None,
) -> str:
    """
    Üzerinde değişiklik yapılan bir mevzuat belgesinin 1. maddesinden son maddesine kadar
    (onaylanan Geçici Madde dahil) tüm maddelerini resmi A4 dikey (Portrait) mevzuat
    formatında tam belge Word (.docx) olarak üretir.
    """
    project_root = Path(__file__).resolve().parents[2]
    # Çok kullanıcılı modda her kullanıcının çıktıları kendi klasörüne yazılır (output_dir)
    exports_dir = Path(output_dir) if output_dir else project_root / "data" / "exports"
    exports_dir.mkdir(parents=True, exist_ok=True)

    mev_id = str(doc_preview.get("mevzuat_id") or "mevzuat")
    slug = mev_id.split(":")[-1]
    if not output_filename:
        output_filename = f"guncellenmis_tam_belge_{slug}.docx"
    output_file = exports_dir / output_filename

    doc = Document()

    section = doc.sections[0]
    section.orientation = WD_ORIENT.PORTRAIT
    section.top_margin = Inches(0.85)
    section.bottom_margin = Inches(0.85)
    section.left_margin = Inches(0.95)
    section.right_margin = Inches(0.95)

    normal_style = doc.styles["Normal"]
    normal_style.font.name = "Times New Roman"
    normal_style.font.size = Pt(11)

    mevzuat_adi = str(doc_preview.get("mevzuat_adi") or "İlgili Mevzuat")
    norm_turu = str(doc_preview.get("norm_turu") or "Mevzuat")
    norm_seviyesi = doc_preview.get("norm_seviyesi", "-")
    modified_count = doc_preview.get("modified_count", doc_preview.get("modified_articles_count", 0))
    articles = doc_preview.get("articles") or doc_preview.get("maddeler") or []

    # Belge Üst Başlığı
    title_p = doc.add_paragraph()
    title_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    title_run = title_p.add_run(mevzuat_adi.upper())
    title_run.bold = True
    title_run.font.size = Pt(13.5)
    title_run.font.color.rgb = RGBColor(0x0F, 0x17, 0x2A)

    sub_p = doc.add_paragraph()
    sub_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
    sub_run = sub_p.add_run(
        f"({norm_turu} — Norm Seviyesi: {norm_seviyesi} | "
        f"Değişiklikler İşlenmiş Güncel Tam Metin — Güncellenen Hüküm Sayısı: {modified_count})"
    )
    sub_run.italic = True
    sub_run.font.size = Pt(9.5)
    sub_run.font.color.rgb = RGBColor(0x47, 0x55, 0x69)

    last_bolum = ""
    for art in articles:
        bolum = str(art.get("bolum") or "").strip()
        if bolum and bolum != last_bolum:
            last_bolum = bolum
            b_p = doc.add_paragraph()
            b_p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            b_p.paragraph_format.space_before = Pt(12)
            b_p.paragraph_format.space_after = Pt(4)
            b_run = b_p.add_run(bolum.upper())
            b_run.bold = True
            b_run.font.size = Pt(11)
            b_run.font.color.rgb = RGBColor(0x1E, 0x29, 0x3B)

        madde_no = str(art.get("madde_no") or "").strip()
        madde_basligi = str(art.get("madde_basligi") or "").strip()
        tam_metin = str(art.get("tam_metin") or "").strip()
        is_mod = bool(art.get("is_modified"))

        h_p = doc.add_paragraph()
        h_p.paragraph_format.space_before = Pt(8)
        h_p.paragraph_format.space_after = Pt(2)
        head_label = f"{madde_no} – {madde_basligi}" if madde_basligi else madde_no
        h_run = h_p.add_run(head_label)
        h_run.bold = True
        h_run.font.size = Pt(11)
        if is_mod:
            h_run.font.color.rgb = RGBColor(0x14, 0x53, 0x2D)
            tag_run = h_p.add_run("  [GÜNCELLENEN / YENİ HÜKÜM]")
            tag_run.bold = True
            tag_run.font.size = Pt(9.5)
            tag_run.font.color.rgb = RGBColor(0x15, 0x80, 0x3D)

        body_p = doc.add_paragraph()
        body_p.paragraph_format.space_after = Pt(6)
        body_run = body_p.add_run(tam_metin)
        body_run.font.size = Pt(11)
        if is_mod:
            body_run.font.color.rgb = RGBColor(0x14, 0x53, 0x2D)

    return str(save_with_fallback(doc.save, output_file))  # dosya Word'de açıksa farklı adla kaydedilir


