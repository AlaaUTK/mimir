"""
Ham metin okuma, ön temizleme ve durum makinesi (state machine) tabanlı mevzuat ayrıştırıcısı.

Belge dosyasını (.pdf, .docx, .txt) okur, üst/alt bilgi, sayfa numarası, ikon ve sayfa geçişi
kırpıntılarını temizler ve Bölüm -> Madde (Normal / Ek / Geçici) -> Fıkra -> Bent hiyerarşisine ayırır.
Belgenin adı, seviyesi ve ayrıştırma düzeni kütüphane tanımından gelir (src/library/store.py).
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterable, Sequence, Any, Dict, List, Optional, Tuple

import pymupdf
from docx import Document as DocxDocument

# ============================================================================
# REGEX KALIPLARI
# ============================================================================

# Bölüm başlığı: BİRİNCİ BÖLÜM, İKİNCİ BÖLÜM vb.
BOLUM_REGEX = re.compile(
    r"^((?:BİRİNCİ|İKİNCİ|ÜÇÜNCÜ|DÖRDÜNCÜ|BEŞİNCİ|ALTINCI|YEDİNCİ|SEKİZİNCİ|DOKUZUNCU|ONUNCU)\s+BÖLÜM)\s*$",
    re.IGNORECASE,
)

# Madde satırı: MADDE 1 -, Madde 3 -, GEÇİCİ MADDE 1 -, EK MADDE 2 – vb.
MADDE_REGEX = re.compile(
    r"^(GEÇİCİ\s+MADDE|Geçici\s+Madde|EK\s+MADDE|Ek\s+Madde|MADDE|Madde)\s+(\d+(?:\s*/\s*[A-ZÇĞİÖŞÜ])?)\s*[-–—.]+\s*(.*)$"
)

# Mevzuat Bilgi Sistemi çıktılarında satır sonuna yapışan dipnot numaraları ("Amaç:12", "şunlardır:51")
FOOTNOTE_TAIL_REGEX = re.compile(r"(?<=[a-zçğıöşüA-ZÇĞİÖŞÜ)][:;.])\d{1,3}$")

# Basit OCR düzeltmeleri (taranmış belgelerden gelen bilinen hatalar)
OCR_FIXES = {
    "givenler": "giyenler",
    "Giivenlik": "Güvenlik",
    "güyenliğine": "güvenliğine",
    "sayih": "sayılı",
    "egitime": "eğitime",
    "Gegici": "Geçici",
    "fakiiltesinin": "fakültesinin",
    "lisansiisti": "lisansüstü",
}

# Fıkra başlangıcı: (1) ..., (2) ...
FIKRA_REGEX = re.compile(r"^\((\d+)\)\s*(.*)$")

# Bent başlangıcı: a) ..., b) ..., ç) ...
BENT_REGEX = re.compile(r"^([a-zçğıöşü])\)(?:\s+(.*))?$")

# Kendi numarasını taşıyan alt sıra: "(1) …"
_PARANTEZLI = re.compile(r"^\(\d{1,2}\)")

# Alt bent (numaralı alt liste): 1) ..., 2) ...
ALT_BENT_REGEX = re.compile(r"^(\d+)\)\s+(.*)$")

# Özel karakter / ikon temizliği (FontAwesome PUA vb.)
PUA_ICONS_REGEX = re.compile(r"[\ue000-\uf8ff]")

# Sayfa numarası kalıpları: "Sayfa 1 / 12", "1 / 20" vb.
PAGE_NUM_REGEX = re.compile(r"^(?:Sayfa\s+)?\d+\s*/\s*\d+$", re.IGNORECASE)

# Resmi Gazete üst bilgi satırı
RG_HEADER_REGEX = re.compile(
    r"^Resm[îi]\s+Gazete\s+Tarihi\s*:.*Resm[îi]\s+Gazete\s+Sayısı\s*:.*$",
    re.IGNORECASE,
)

# Web/PDF üst ve alt bilgi (Header/Footer) gürültü satırları
NOISE_EXACT_LINES = {
    "MEVZUAT BİLGİ SİSTEMİ",
    "Aranacak ifade/sayıyı yazınız...",
    "Anasayfa",
    "T.C. CUMHURBAŞKANLIĞI",
    "Sıkça Sorulan Sorular (SSS)",
    "İletişim Formu",
    "EN",
    "ÖĞRENCİ İŞLERİ DAİRE BAŞKANLIĞI",
    "Hakkımızda",
    "Yardım",
    "Resmî Gazete",
    "Faydalı Linkler",
    "Bize Ulaşın",
    "T.C. Cumhurbaşkanlığı Külliyesi",
    "Hukuk ve Mevzuat Genel Müdürlüğü 06560 Beştepe / Ankara",
    "T.C. Cumhurbaşkanlığı Genel Sekreterliği Hukuk ve Mevzuat Genel Müdürlüğü",
}

# Belge sonu kesme (cutoff) işaretçileri (bu satırlardan sonrası dipnot/tablo/footer gürültüsüdür)
DIPNOT_CIZGISI = re.compile(r"^_{4,}$")
_DIPNOT_SATIRI = re.compile(r"^\(?\d{1,2}\)?\s*\d{1,2}/\d{1,2}/\d{4}\s+tarihli")
DOCUMENT_END_CUTOFF_PATTERNS = [
    DIPNOT_CIZGISI,
    re.compile(r"^Son\s+Güncelleme\s*:", re.IGNORECASE),
    re.compile(r"^Yönetmeliğin\s+Yayımlandığı\s+Resm[îi]\s+Gazete", re.IGNORECASE),
    re.compile(r".*ANA\s+KANUNA\s+İŞLENEMEYEN\s+HÜKÜMLER.*", re.IGNORECASE),
    re.compile(r".*MEVZUATIN\s+YÜRÜRLÜĞE\s+GİRİŞ\s+TARİHİNİ\s+GÖSTERİR.*", re.IGNORECASE),
    # Yönetmelik ekleri (örnek taslaklar, tablolar) madde metni değildir
    re.compile(r"^EK\s*[-–]\s*\d+\s*$"),
]

# Tarayıcıdan PDF yazdırma sırasında eklenen tarih/URL/sayfa başlığı gürültüsü
PRINT_TIMESTAMP_REGEX = re.compile(r"^\d{2}\.\d{2}\.\d{4}\s+\d{2}:\d{2}$")
PRINT_URL_REGEX = re.compile(r"^https?://(?:www\.)?mevzuat\.gov\.tr/.*$", re.IGNORECASE)
PRINT_TITLE_BANNER_REGEX = re.compile(r".*\|\s*ÖĞRENCİ\s+İŞLERİ.*", re.IGNORECASE)


# ============================================================================
# ADIM 2: HAM METİN OKUMA VE ÖN TEMİZLEME FONKSİYONLARI
# ============================================================================

# Satırın yeni bir paragraf başlattığını gösteren iç işaret; ayrıştırıcıya girmeden satırdan ayrılır
PARAGRAF = "\x01"
_MADDE_SATIRI = re.compile(r"^(?:(?:GEÇİCİ|Geçici|EK|Ek)\s+)?(?:MADDE|Madde)\s+\d")
KUCUK_PUNTO = 0.3


def _satir_boyutu(line: Dict[str, Any]) -> float:
    return max((s.get("size", 0.0) for s in line.get("spans", []) if s.get("text", "").strip()), default=0.0)


def _dipnot_basi(line: Dict[str, Any], govde: float) -> bool:
    """Gövdeden küçük puntolu ve üst simge numarayla başlayan satır ("¹ 2/7/2018 tarihli ve 703 sayılı KHK'nin …")."""
    parcalar = [s for s in line.get("spans", []) if s.get("text", "").strip()]
    boyut = _satir_boyutu(line)
    if not parcalar or boyut >= govde - KUCUK_PUNTO:
        return False
    ilk = parcalar[0]
    return bool(re.fullmatch(r"\(?[\d*]{1,4}\)?", ilk["text"].strip())) and (
        bool(int(ilk.get("flags", 0)) & 1) or ilk.get("size", 0) < boyut - 2
    )


def _dipnot_satirlari(sayfalar: List[List[Dict[str, Any]]], govde: float) -> set:
    """
    Sayfa altındaki dipnotların satırları (id kümesi). Dipnot, numaralı ilk satırdan sayfa sonuna kadar süren küçük
    puntolu bloktur; önceki sayfanın dipnotu bitmeden sayfa değiştiyse sonraki sayfanın altındaki numarasız blok da
    dipnottur. Numaralı dipnotu olmayan belgede hiçbir satır dipnot sayılmaz.
    """
    if not any(_dipnot_basi(l, govde) for s in sayfalar for l in s):
        return set()
    atilan: set = set()
    suruyor = False
    for satirlar in sayfalar:
        sirali = sorted(satirlar, key=lambda l: l["bbox"][1])
        blok: List[Dict[str, Any]] = []
        for l in reversed(sirali):
            metin = "".join(s.get("text", "") for s in l.get("spans", [])).strip()
            if metin and _satir_boyutu(l) >= govde - KUCUK_PUNTO and not re.fullmatch(r"[\d\s/\-–]{1,9}", metin):
                break
            blok.insert(0, l)
        if not suruyor:
            ilk = next((i for i, l in enumerate(blok) if _dipnot_basi(l, govde)), None)
            blok = blok[ilk:] if ilk is not None else []
        atilan |= {id(l) for l in blok}
        suruyor = bool(blok)
    return atilan


def _sol_kenar(satirlar: List[Dict[str, Any]]) -> Optional[int]:
    """Sık kullanılan (en az üç satır) hizaların en solda olanı."""
    sol: Dict[int, int] = defaultdict(int)
    for l in satirlar:
        sol[round(l["bbox"][0])] += 1
    return min((x for x, n in sol.items() if n >= 3), default=min(sol, default=None))


def _paragraf_baslari(satirlar: List[Dict[str, Any]], belge_kenari: Optional[int] = None) -> set:
    """İlk satır girintisiyle başlayan satırlar (id kümesi): sayfanın sol kenarından içeride ve solunda başka parça yok."""
    kenar = _sol_kenar(satirlar)
    if kenar is None:
        return set()
    # Az satırlı sayfada bütün satırlar girintili görünebilir; belgenin sol kenarında tek satır bile varsa o esas alınır
    if belge_kenari is not None and 12 <= kenar - belge_kenari <= 60 and any(
        abs(l["bbox"][0] - belge_kenari) <= 2 for l in satirlar
    ):
        kenar = belge_kenari
    out = set()
    for l in satirlar:
        x, y = l["bbox"][0], l["bbox"][1]
        if 12 <= x - kenar <= 60 and not any(
            o is not l and abs(o["bbox"][1] - y) < 4 and o["bbox"][0] < x for o in satirlar
        ):
            out.add(id(l))
    return out


def extract_lines_from_pdf(pdf_path: Path, font_filter: bool = True, paragraf_isaretle: bool = False) -> List[str]:
    """
    PDF dosyasından satırları çıkarır. `paragraf_isaretle` verilirse girintiyle başlayan satırların başına PARAGRAF
    işareti konur ve dipnotu olmayan belgelerin küçük puntolu tablo satırları da alınır.
    Tarayıcıdan basılmış (Print-to-PDF) mevzuat belgelerinde sayfa geçişlerinde
    oluşan yatay kesilmiş hayalet karakter kırpıntılarını (örn. aynı y koordinatında
    çok sayıda 1-4 karakterlik parçacık) koordinat analiziyle filtreler.
    """
    doc = pymupdf.open(pdf_path)
    raw_lines: List[str] = []

    # Gövde metninin yazı boyutu (karakter ağırlıklı en sık boyut). Bundan belirgin biçimde
    # küçük satırlar dipnot, tarayıcı üst/alt bilgisi veya site alt bilgisidir ve atılır.
    # (Örn. 2547 s. Kanunda değişiklik dipnotları 10 pt, gövde 12 pt.)
    size_weights: Dict[float, int] = defaultdict(int)
    madde_boyutlari: Dict[float, int] = defaultdict(int)
    sayfa_sozlukleri = [page.get_text("dict") for page in doc]
    for page_dict in sayfa_sozlukleri:
        for block in page_dict.get("blocks", []):
            for line in block.get("lines", []):
                spans = line.get("spans", [])
                text = "".join(s.get("text", "") for s in spans).strip()
                if text and spans:
                    boyut = round(max(s.get("size", 0) for s in spans), 1)
                    size_weights[boyut] += len(text)
                    if _MADDE_SATIRI.match(text):
                        madde_boyutlari[boyut] += 1
    body_size = max(size_weights.items(), key=lambda kv: kv[1])[0] if size_weights else 0.0
    # Uzun ek listeleri gövdeden ağır basan belgede gövde boyutunu madde satırları gösterir
    if madde_boyutlari:
        boyut, adet = max(madde_boyutlari.items(), key=lambda kv: kv[1])
        if adet >= 5 and boyut > body_size:
            body_size = boyut
    sayfa_satirlari = [
        [l for b in d.get("blocks", []) if b.get("type") == 0 for l in b.get("lines", [])] for d in sayfa_sozlukleri
    ]
    dipnot = _dipnot_satirlari(sayfa_satirlari, body_size) if font_filter else set()
    belge_kenari = _sol_kenar([l for s in sayfa_satirlari for l in s if id(l) not in dipnot]) if paragraf_isaretle else None
    kenar_payi = 0.0
    if paragraf_isaretle and not dipnot:
        # Dipnotsuz belgede küçük punto tablo metnidir; yalnızca sayfa kenarındaki antet ve form bilgisi atılır
        font_filter, min_size, kenar_payi = False, 0.0, 0.1
    # OCR çıktılarında punto satırdan satıra değiştiği için boyut süzgeci uygulanmaz
    min_size = body_size - 1.0 if font_filter else 0.0

    for page, page_dict, satirlar in zip(doc, sayfa_sozlukleri, sayfa_satirlari):
        page_height = page.rect.height
        paragraf = _paragraf_baslari([l for l in satirlar if id(l) not in dipnot], belge_kenari) if paragraf_isaretle else set()

        # Sayfadaki tüm metin satırlarını (y0, y1, text) olarak topla
        page_line_items: List[Tuple[float, float, str, str]] = []
        y_bucket_counts: Dict[float, List[str]] = defaultdict(list)

        for block in page_dict.get("blocks", []):
            if block.get("type") != 0:
                continue
            for line in block.get("lines", []):
                spans = line.get("spans", [])
                if id(line) in dipnot or (spans and max(s.get("size", 0) for s in spans) < min_size):
                    continue
                # Satır içindeki üst simge (superscript, flags bit 0) küçük punto parçalar dipnot
                # numaralarıdır ("kurulur.¹"); madde/liste numaraları gibi normal parçalar korunur.
                text = "".join(
                    span.get("text", "")
                    for span in spans
                    if not (
                        font_filter
                        and (int(span.get("flags", 0)) & 1)
                        and span.get("size", 0) < min_size
                        and span.get("text", "").strip().isdigit()
                    )
                )
                text = PUA_ICONS_REGEX.sub("", text).replace("\xa0", " ").strip()
                if not text:
                    continue
                y0, y1 = float(line["bbox"][1]), float(line["bbox"][3])
                if kenar_payi and _satir_boyutu(line) < body_size - 1.0 and (
                    y0 < page_height * kenar_payi or y0 > page_height * (1 - kenar_payi / 1.25)
                ):
                    continue
                y_key = round(y0, 1)
                page_line_items.append((y0, y1, text, PARAGRAF if id(line) in paragraf else ""))
                y_bucket_counts[y_key].append(text)

        for y0, y1, text, isaret in page_line_items:
            y_key = round(y0, 1)
            same_y_texts = y_bucket_counts[y_key]

            # 1) Sayfa alt/üst sınırında aynı y koordinatına dağılmış kesik harf kırpıntıları
            if (y0 < 35.0 or y1 > page_height - 35.0) and len(same_y_texts) >= 3:
                avg_len = sum(len(t) for t in same_y_texts) / len(same_y_texts)
                if avg_len <= 6.0:
                    continue

            # 2) Sayfa en üstünde önceki sayfadan sarkan tek harflik kuyruk (örn. 'ğ', '( )')
            if y0 < 65.0 and len(text) <= 3 and not re.match(r"^[a-zçğıöşü]\)$", text):
                continue

            raw_lines.append(isaret + text)

    doc.close()
    return raw_lines


def read_raw_document(file_path: Path, font_filter: bool = True, paragraf_isaretle: bool = False) -> List[str]:
    """PDF, DOCX veya TXT dosyasını okuyarak ham satır listesi döndürür."""
    ext = file_path.suffix.lower()
    if ext == ".pdf":
        return extract_lines_from_pdf(file_path, font_filter=font_filter, paragraf_isaretle=paragraf_isaretle)
    elif ext == ".docx":
        doc = DocxDocument(file_path)
        isaret = PARAGRAF if paragraf_isaretle else ""  # Word'de her paragraf ayrı satırdır
        return [isaret + p.text.replace("\xa0", " ").strip() for p in doc.paragraphs if p.text.strip()]
    elif ext == ".txt":
        content = file_path.read_text(encoding="utf-8")
        return [line.replace("\xa0", " ").strip() for line in content.splitlines() if line.strip()]
    else:
        raise ValueError(f"Desteklenmeyen dosya uzantısı: {ext}")


def clean_raw_lines(
    raw_lines: List[str], doc_title: str = "", kurum_adlari: Sequence[str] = (), sayfa_satirlari: Sequence[str] = ()
) -> List[str]:
    """
    Adım 2: Mevzuat metinlerindeki biçimsel gürültüleri temizler:
    - Üst/alt bilgiler (Header/Footer), sayfa numaraları, Resmi Gazete üst bilgileri
    - Belge başındaki tekrar eden web başlıkları
    - Belge sonundaki güncelleme tarihi, sosyal medya ve RG değişiklik tabloları
    - Aynı satıra dağılmış tek kelimelik PDF sütun kırılmalarını (örn. 04_azami_sureler)
      fıkra ve bent başlarını koruyarak birleştirir.
    """
    cleaned: List[str] = []

    # Kütüphanenin tanımladığı sayfa üst/alt bilgisi kalıpları (kurum adı, adres, bağlantı satırı)
    kaliplar = [re.compile(k, re.IGNORECASE) for k in sayfa_satirlari]
    son_madde = max((i for i, s in enumerate(raw_lines) if MADDE_REGEX.match(s.lstrip(PARAGRAF).strip())), default=-1)
    dipnotta = False
    for sira, line in enumerate(raw_lines):
        isaret = PARAGRAF if line.startswith(PARAGRAF) else ""
        line = PUA_ICONS_REGEX.sub("", line.lstrip(PARAGRAF)).replace("\xa0", " ").strip()
        line = re.sub(r"\s+", " ", line)
        line = FOOTNOTE_TAIL_REGEX.sub("", line)
        if not line:
            continue

        # Ardından madde gelen çizgi belgenin sonu değil sayfa altı dipnotun başıdır; dipnot sıradaki fıkra ya da maddeye kadar atlanır
        if DIPNOT_CIZGISI.match(line) and sira < son_madde:
            dipnotta = True
            continue
        if dipnotta and not _DIPNOT_SATIRI.match(line) and (MADDE_REGEX.match(line) or re.match(r"^\(\d+\)", line)):
            dipnotta = False
        if dipnotta:
            continue

        # Belge sonu kesme kontrolü
        if any(pat.match(line) for pat in DOCUMENT_END_CUTOFF_PATTERNS):
            break

        # Bilinen sabit gürültü satırları
        if line in NOISE_EXACT_LINES or any(k.match(line) for k in kaliplar):
            continue
        if line.startswith("2020 Tüm Hakları Saklıdır"):
            continue
        if PAGE_NUM_REGEX.match(line) or RG_HEADER_REGEX.match(line):
            continue
        if (
            PRINT_TIMESTAMP_REGEX.match(line)
            or PRINT_URL_REGEX.match(line)
            or PRINT_TITLE_BANNER_REGEX.match(line)
        ):
            continue

        cleaned.append(isaret + line)

    # Belge başındaki tekrar eden başlık satırlarını temizle
    # (İlk 'BİRİNCİ BÖLÜM' veya '<kurum> Senatosu’nun' satırına kadar olan üst başlık gürültüsü)
    start_idx = 0
    for idx, line in enumerate(c.lstrip(PARAGRAF) for c in cleaned[:15]):
        if BOLUM_REGEX.match(line) or any(line.startswith(f"{k} Senatosu") for k in kurum_adlari):
            start_idx = idx
            break
    cleaned = cleaned[start_idx:]

    return cleaned


# ============================================================================
# ADIM 3: DURUM MAKİNESİ (STATE MACHINE) TABANLI PARSER
# ============================================================================

@dataclass
class BentItem:
    bent_no: str
    metin: str
    alt_bentler: List[str] = field(default_factory=list)
    ayrac: str = ")"

    def to_dict(self) -> Dict[str, Any]:
        data: Dict[str, Any] = {
            "bent_no": self.bent_no,
            "metin": self.metin.strip(),
        }
        if self.alt_bentler:
            data["alt_bentler"] = [ab.strip() for ab in self.alt_bentler]
        return data


@dataclass
class FikraItem:
    fikra_no: int
    metin: str = ""
    bentler: List[BentItem] = field(default_factory=list)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "fikra_no": self.fikra_no,
            "metin": self.metin.strip(),
            "bentler": [b.to_dict() for b in self.bentler],
        }


@dataclass
class MaddeItem:
    madde_id: str
    bolum: str
    madde_no: str
    madde_basligi: str
    fikralar: List[FikraItem] = field(default_factory=list)

    @property
    def tam_metin(self) -> str:
        parts: List[str] = []
        for f in self.fikralar:
            f_prefix = f"({f.fikra_no}) " if len(self.fikralar) > 1 or f.fikra_no >= 1 else ""
            if f.metin:
                parts.append(f"{f_prefix}{f.metin.strip()}")
            for b in f.bentler:
                parts.append(f"{b.bent_no}{b.ayrac} {b.metin.strip()}")
                for idx, ab in enumerate(b.alt_bentler, start=1):
                    parts.append(ab.strip() if _PARANTEZLI.match(ab) else f"{idx}) {ab.strip()}")
        return "\n".join(parts).strip()

    def to_dict(self) -> Dict[str, Any]:
        return {
            "madde_id": self.madde_id,
            "bolum": self.bolum,
            "madde_no": self.madde_no,
            "madde_basligi": self.madde_basligi,
            "tam_metin": self.tam_metin,
            "fikralar": [f.to_dict() for f in self.fikralar],
        }


def _is_likely_heading_line(line: str) -> bool:
    """
    Bir satırın 'Madde Başlığı' (veya Bölüm alt başlığı) olup olmadığını denetler.
    Mevzuatlarda madde başlıkları MADDE X satırının hemen üstünde yer alır,
    nokta/noktalı virgül/iki nokta ile bitmez ve fıkra/bent kalıbı taşımaz.
    """
    if not line or len(line) > 95:
        return False
    if BOLUM_REGEX.match(line) or MADDE_REGEX.match(line):
        return False
    if FIKRA_REGEX.match(line) or BENT_REGEX.match(line) or ALT_BENT_REGEX.match(line):
        return False
    # Cümle sonu noktalama işaretleriyle biten satırlar normal metin devamıdır
    if line.endswith((".", ":", ";", "!", "?")):
        return False
    # Parantez içi RG değişikliği veya numarayla başlayan satırlar başlık değildir
    if line.startswith("(") or re.match(r"^\d+", line):
        return False
    return True


def _normalize_madde_no_and_id(
    raw_type: str, raw_num: str, madde_prefix: str
) -> Tuple[str, str]:
    """
    Madde tipini ve numarasını standartlaştırır:
      - 'MADDE', '15'        -> ('Madde 15', 'madde:<prefix>_m15')
      - 'EK MADDE', '1'      -> ('Ek Madde 1', 'madde:<prefix>_em1')
      - 'GEÇİCİ MADDE', '2'  -> ('Geçici Madde 2', 'madde:<prefix>_gm2')
    """
    ascii_type = (
        re.sub(r"\s+", " ", raw_type.strip())
        .upper()
        .replace("İ", "I")
        .replace("Ç", "C")
    )
    num = re.sub(r"\s+", "", raw_num.strip())  # "53 / A" -> "53/A"
    if "/" in num:
        # 2547 s. Kanun 53/A, 53/B ... maddeleri: madde_no 'Madde 53/A', kimlik '..._m53a'
        base, suffix = num.split("/", 1)
        id_num = base + {"Ç": "ch", "Ğ": "gh", "İ": "ih", "Ö": "oh", "Ş": "sh", "Ü": "uh"}.get(suffix, suffix.lower())
        return f"Madde {base}/{suffix}", f"madde:{madde_prefix}_m{id_num}"
    if "GECICI" in ascii_type:
        return f"Geçici Madde {num}", f"madde:{madde_prefix}_gm{num}"
    elif "EK" in ascii_type:
        return f"Ek Madde {num}", f"madde:{madde_prefix}_em{num}"
    else:
        return f"Madde {num}", f"madde:{madde_prefix}_m{num}"


def _tr_lower(text: str) -> str:
    """Türkçe kurallarına uygun küçük harfe çevirme (I -> ı, İ -> i)."""
    return text.replace("I", "ı").replace("İ", "i").lower()


def _tr_sentence_case(text: str) -> str:
    """'DAYANAK VE KAPSAM' -> 'Dayanak ve kapsam' (Türkçe büyük/küçük harf kurallarıyla)."""
    low = _tr_lower(text.strip())
    if not low:
        return low
    first = low[0]
    first = "İ" if first == "i" else ("I" if first == "ı" else first.upper())
    return first + low[1:]


def _short_title_from_text(text: str, max_words: int = 8) -> str:
    """Başlığı olmayan madde için metnin ilk kelimelerinden kısa başlık üretir."""
    words = re.sub(r"\s+", " ", text).strip().split(" ")
    title = " ".join(words[:max_words]).rstrip(",;:")
    return title + ("…" if len(words) > max_words else "")


def _join_continuation(existing: str, new_line: str) -> str:
    """Tire ile bölünmüş veya alt satıra sarkmış cümleleri temiz biçimde birleştirir."""
    if not existing:
        return new_line.strip()
    return f"{existing.rstrip()} {new_line.lstrip()}".strip()


# "a. (Değişik: …) Öğretim …" biçimindeki bentler ve Türkçe alfabedeki sonraki harf (ç, ğ, ı, ö, ş, ü atlanabilir)
_NOKTALI_BENT = re.compile(r"^([a-zçğıöşü])\.\s*(?=[(A-ZÇĞİÖŞÜ])(.*)$")
_HARFLER = "abcçdefgğhıijklmnoöprsştuüvyz"
_SONRAKI_HARF = {h: tuple(_HARFLER[i + 1: i + 3]) for i, h in enumerate(_HARFLER)}
# Fıkra başlatmayan satır başları: madde işaretleri, sıra numaraları, (a) / (I) / I- ile başlayan alt sıralar
_SIRA_BASI = re.compile(
    r"^(?:[•\-–—●▪*]|\(?\d{1,3}\s*[.)\-–]|\(?[IVX]{1,5}\s*[.)\-–]|\(?[A-ZÇĞİÖŞÜa-zçğıöşü]{1,2}\s*[.)]|"
    r"\((?:Ek|Değişik|Mülga|İptal)[^)]*?(?:bent|cümle|paragraf|ibare))"
)
_ROMEN = re.compile(r"^\(?[IVX]{1,5}\s*[.)\-–]")
_YALNIZ_NOT = re.compile(r"^\([^()]*(?:\([^()]*\)[^()]*)*\)\s*$")


def _yeni_fikra_mi(line: str, madde: MaddeItem, fikra: Optional[FikraItem], bent: Optional[BentItem]) -> bool:
    """Numarasız fıkralı maddede girintiyle başlayan satır yeni fıkra mı, yoksa açık cümlenin devamı mı?"""
    if fikra is None or _SIRA_BASI.match(line) or line[0].islower():
        return False
    if any(_ROMEN.match(p) for f in madde.fikralar for p in (f.metin, *(b.metin for b in f.bentler))) or \
            any(re.search(r"(?:^|[.:;]\s)I\s*[-–.)]\s", f.metin) for f in madde.fikralar):
        return False  # I-, II- başlıklarıyla bölünmüş maddede paragraflar fıkra sırasını göstermez
    onceki = (bent.alt_bentler[-1] if bent.alt_bentler else bent.metin) if bent is not None else fikra.metin
    if len(madde.fikralar) == 1 and bent is None and _YALNIZ_NOT.match(fikra.metin) and not re.search(r"fıkra|Mülga", fikra.metin):
        return False  # "(Değişik: 17/8/1983-2880/3 md.)" notu ilk fıkranın başıdır
    # Virgülle biten bent ya da yarım cümle: satır, sıralamadan sonra tamamlanan cümledir ("… günden, / Az olamaz.")
    return onceki.rstrip()[-1:] in ".:;!?)”\"" and not (bent is not None and onceki.rstrip().endswith(";") and len(line) < 60)


class MevzuatStateMachineParser:
    """
    Adım 3: Kural Tabanlı Durum Makinesi (State Machine) Mevzuat Ayrıştırıcısı.
    Bölüm -> Madde -> Fıkra -> Bent hiyerarşisini durum değişkenleriyle takip eder.
    """

    def __init__(self, metadata: Dict[str, Any]) -> None:
        self.metadata = metadata
        self.madde_prefix: str = metadata["madde_prefix"]

    def parse_lines(self, lines: List[str]) -> Dict[str, Any]:
        mode = self.metadata.get("parse_mode", "standard")
        if self.metadata.get("ocr"):
            lines = [self._apply_ocr_fixes(line) for line in lines]

        if mode == "ders_sayimi":
            maddeler = self._parse_ders_sayimi_lines(lines)
        elif mode == "cevrimici_sinav":
            maddeler = self._parse_cevrimici_sinav_lines(lines)
        elif mode == "azami_sureler":
            maddeler = self._parse_senato_esaslari_lines(lines)
        elif mode == "numbered_items":
            maddeler = self._parse_numbered_items(lines)
        elif mode == "prose":
            maddeler = self._parse_prose(lines)
        else:
            if mode == "madde_colon":
                lines = self._preprocess_madde_colon(lines)
            elif mode == "numbered_sections":
                lines = self._preprocess_numbered_sections(lines)
            lines = self._preprocess_colon_titles(lines)
            maddeler = self._parse_standard_mevzuat_lines(lines)
            if self.metadata.get("mulga_ayikla"):
                maddeler = self.mulga_ayikla(maddeler)

        return self.belge_sozlugu(self._finalize(maddeler))

    def belge_sozlugu(self, maddeler: List[MaddeItem]) -> Dict[str, Any]:
        return {
            "mevzuat_id": self.metadata["mevzuat_id"],
            "ad": self.metadata["ad"],
            "kisa_ad": self.metadata.get("kisa_ad") or self.metadata["ad"],
            "madde_prefix": self.madde_prefix,
            "norm_turu": self.metadata["norm_turu"],
            "norm_seviyesi": self.metadata["norm_seviyesi"],
            "degistirilemez": bool(self.metadata.get("degistirilemez")),
            "yururluk_tarihi": self.metadata["yururluk_tarihi"],
            "kaynak_dosya": self.metadata.get("kaynak_dosya", ""),
            "maddeler": [m.to_dict() for m in maddeler],
        }

    # ------------------------------------------------------------------
    # Ortak ön/son işlemler
    # ------------------------------------------------------------------
    @staticmethod
    def _apply_ocr_fixes(line: str) -> str:
        for wrong, right in OCR_FIXES.items():
            line = re.sub(rf"\b{re.escape(wrong)}\b", right, line)
        return line

    @staticmethod
    def _preprocess_colon_titles(lines: List[str]) -> List[str]:
        """
        Kanun metinlerinde madde başlıkları 'Amaç:' gibi iki nokta ile biter ve
        MADDE satırının hemen üstünde durur. Bu satırları başlık olarak tanınabilir
        hâle getirir (sondaki ':' kaldırılır); aksi halde başlık önceki maddenin
        metnine karışır.
        """
        out = list(lines)
        for i in range(len(out) - 1):
            line = out[i]
            if (
                line.endswith(":")
                and len(line) <= 95
                and MADDE_REGEX.match(out[i + 1])
                and not FIKRA_REGEX.match(line)
                and not BENT_REGEX.match(line)
                and not re.match(r"^\d", line)
            ):
                out[i] = line[:-1].rstrip()
        return out

    @staticmethod
    def _preprocess_madde_colon(lines: List[str]) -> List[str]:
        """'Madde 3: Program Süresi' -> ['Program Süresi', 'MADDE 3 –'] dönüşümü."""
        out: List[str] = []
        for line in lines:
            m = re.match(r"^(?:MADDE|Madde)\s+(\d+)\s*:\s*(.*)$", line)
            if m:
                title = m.group(2).strip()
                if title:
                    out.append(title)
                out.append(f"MADDE {m.group(1)} –")
            else:
                out.append(line)
        return out

    @staticmethod
    def _preprocess_numbered_sections(lines: List[str]) -> List[str]:
        """
        '1. DAYANAK', '2. KAPSAM' gibi büyük harfli numaralı bölüm başlıklarını
        ['Dayanak', 'MADDE 1 –'] biçimine çevirir. İlk bölümden önceki satırlar
        (sayfa başlığı) atılır.
        """
        out: List[str] = []
        started = False
        expected = 1
        for line in lines:
            m = re.match(r"^(\d{1,2})\.\s+([A-ZÇĞİÖŞÜ][A-ZÇĞİÖŞÜ0-9\s,/()\-–'’]+)$", line)
            if m and int(m.group(1)) == expected:
                started = True
                expected += 1
                out.append(_tr_sentence_case(m.group(2)))
                out.append(f"MADDE {m.group(1)} –")
                continue
            if started:
                out.append(line)
        return out

    def _finalize(self, maddeler: List[MaddeItem]) -> List[MaddeItem]:
        """Boş maddeleri atar, yinelenen kimlikleri ayıklar, başlıksız maddelere kısa başlık verir."""
        seen: set = set()
        result: List[MaddeItem] = []
        for m in maddeler:
            if m.madde_id in seen or not m.tam_metin.strip():
                continue
            seen.add(m.madde_id)
            if not m.madde_basligi:
                first = next((f.metin for f in m.fikralar if f.metin.strip()), "")
                if first:
                    m.madde_basligi = _short_title_from_text(re.sub(r"^\([^)]*\)\s*", "", first))
            result.append(m)
        return result

    # ------------------------------------------------------------------
    # Numarasız / serbest biçimli belgeler
    # ------------------------------------------------------------------
    def _strip_title_lines(self, lines: List[str]) -> List[str]:
        """Belgenin başında sayfa başlığı olarak tekrar eden satırları atar."""
        title_words = set(_tr_lower(self.metadata.get("ad", "")).replace("’", " ").split())
        title_words |= {"üniversitesi", "ilişkin", "senato", "kararı"}
        for k in self.metadata.get("kurum_adlari") or []:
            title_words |= set(_tr_lower(k).split())
        idx = 0
        while idx < len(lines):
            words = set(re.findall(r"[0-9a-zçğıöşü]+", _tr_lower(lines[idx])))
            if words and words <= title_words:
                idx += 1
                continue
            break
        return lines[idx:]

    def _parse_prose(self, lines: List[str]) -> List[MaddeItem]:
        """
        Madde numarası taşımayan kısa Senato kararı / uygulama esası metinlerini tek
        maddeye, paragraflarını fıkralara dönüştürür. Web çıktısında iki kez basılmış
        paragraflar ayıklanır.
        """
        body = self._strip_title_lines(lines)
        paragraphs: List[str] = []
        buffer = ""
        for line in body:
            if re.match(r"^\d{1,2}\.\d{1,2}\.\d{4}$", line):  # tek başına tarih satırı
                continue
            buffer = _join_continuation(buffer, line)
            if line.endswith((".", ":", ";")):
                paragraphs.append(buffer.strip())
                buffer = ""
        if buffer.strip():
            paragraphs.append(buffer.strip())

        unique: List[str] = []
        for p in paragraphs:
            if p not in unique and not any(p in u for u in unique):
                unique.append(p)
        # Belge başlığı tekrarının yapıştığı paragrafları temizle
        unique = [p for p in unique if len(p) > 25]

        if not unique:
            return []
        madde = MaddeItem(
            madde_id=f"madde:{self.madde_prefix}_m1",
            bolum="UYGULAMA ESASLARI",
            madde_no="Madde 1",
            madde_basligi=self.metadata.get("kisa_ad") or "Uygulama Esasları",
            fikralar=[FikraItem(fikra_no=i, metin=p) for i, p in enumerate(unique, start=1)],
        )
        return [madde]

    def _parse_numbered_items(self, lines: List[str]) -> List[MaddeItem]:
        """
        YÖK Genel Kurul kararlarındaki '1) ...', '2. ...' biçimli numaralı esasları
        Madde 1..N olarak ayrıştırır. İlk esastan önceki giriş metni 'Giriş' maddesi
        olur. Numaralar sırayla ilerlemek zorundadır (tarih, kanun numarası gibi
        satır başı sayıların esas sanılmasını önler). OCR'nin '1.' yerine okuduğu
        'L ' / 'I. ' de birinci esas kabul edilir.
        """
        items: List[Tuple[int, List[str]]] = []
        intro: List[str] = []
        expected = 1
        for line in lines:
            m = re.match(r"^(\d{1,2})\s*[).,](?!\d)\s*(.*)$", line)
            if m and int(m.group(1)) == expected:
                items.append((expected, [m.group(2)]))
                expected += 1
                continue
            if expected == 1 and re.match(r"^(?:L|I|l)\.?\s+[A-ZÇĞİÖŞÜ]", line):
                items.append((1, [re.sub(r"^(?:L|I|l)\.?\s+", "", line)]))
                expected = 2
                continue
            if items:
                items[-1][1].append(line)
            else:
                intro.append(line)

        maddeler: List[MaddeItem] = []
        if intro:
            maddeler.append(
                MaddeItem(
                    madde_id=f"madde:{self.madde_prefix}_giris",
                    bolum="GİRİŞ",
                    madde_no="Giriş",
                    madde_basligi="Dayanak ve karar",
                    fikralar=[FikraItem(fikra_no=1, metin=" ".join(intro))],
                )
            )
        for num, body in items:
            fikra = FikraItem(fikra_no=1, metin="")
            bent: Optional[BentItem] = None
            for line in body:
                mb = BENT_REGEX.match(line)
                if mb:
                    bent = BentItem(bent_no=mb.group(1), metin=(mb.group(2) or "").strip())
                    fikra.bentler.append(bent)
                elif bent is not None:
                    bent.metin = _join_continuation(bent.metin, line)
                else:
                    fikra.metin = _join_continuation(fikra.metin, line)
            maddeler.append(
                MaddeItem(
                    madde_id=f"madde:{self.madde_prefix}_m{num}",
                    bolum="UYGULAMA ESASLARI",
                    madde_no=f"Madde {num}",
                    madde_basligi="",
                    fikralar=[fikra],
                )
            )
        return maddeler

    def _lookahead_extract_titles(
        self, lines: List[str]
    ) -> Tuple[Dict[int, str], Dict[int, str], set]:
        """
        1. Geçiş (Ön Tarama):
        - 'BİRİNCİ BÖLÜM' satırından hemen sonra gelen bölüm başlığını (örn. 'Başlangıç Hükümleri')
          ve 'MADDE X' satırından hemen önce gelen madde başlığını (örn. 'Amaç', 'Mazeret Sınavları')
          tespit eder ve bu başlık satırlarının indekslerini işaretler.
        Böylece madde başlıkları bir önceki maddenin son fıkrasına/bendine karışmaz.
        """
        bolum_titles: Dict[int, str] = {}
        madde_titles: Dict[int, str] = {}
        consumed_indices: set = set()

        # A) Madde başlıklarını MADDE satırından geriye doğru (1 veya 2 satır) yakala
        for i, line in enumerate(lines):
            if MADDE_REGEX.match(line):
                title_parts: List[str] = []
                prev_idx = i - 1
                if prev_idx >= 0 and _is_likely_heading_line(lines[prev_idx]):
                    # Eğer hemen bir üst satır BÖLÜM satırı değilse başlık adayıdır
                    title_parts.insert(0, lines[prev_idx])
                    consumed_indices.add(prev_idx)

                    # Uzun madde başlığı 2 satıra bölünmüş olabilir
                    # (Örn: 'Notların verilmesi, açıklanması ve maddi hata' / 'düzeltmeleri')
                    prev2_idx = i - 2
                    if (
                        prev2_idx >= 0
                        and prev2_idx not in consumed_indices
                        and _is_likely_heading_line(lines[prev2_idx])
                        and not BOLUM_REGEX.match(lines[prev2_idx - 1] if prev2_idx > 0 else "")
                    ):
                        # Eğer üstteki satır küçük harfle başlıyorsa veya bağlaçla bitiyorsa 2 satırlı madde başlığıdır
                        if lines[prev_idx][0].islower() or lines[prev2_idx].endswith(
                            ("ve", "ile", "amacıyla", "ilişkin", "hakkında")
                        ):
                            title_parts.insert(0, lines[prev2_idx])
                            consumed_indices.add(prev2_idx)

                madde_titles[i] = " ".join(title_parts).strip()

        # B) Bölüm alt başlıklarını BÖLÜM satırından ileriye doğru yakala
        for i, line in enumerate(lines):
            m_bolum = BOLUM_REGEX.match(line)
            if m_bolum:
                bolum_header = m_bolum.group(1).upper()
                sub_parts: List[str] = []
                k = i + 1
                while (
                    k < len(lines)
                    and k not in consumed_indices
                    and not MADDE_REGEX.match(lines[k])
                    and not BOLUM_REGEX.match(lines[k])
                ):
                    sub_parts.append(lines[k])
                    consumed_indices.add(k)
                    k += 1
                sub_title = " ".join(sub_parts).strip()
                if not sub_title and i + 2 < len(lines) and MADDE_REGEX.match(lines[i + 2]):
                    # Bölüm satırı ile ilk Madde arasında tek bir başlık satırı varsa
                    # (Örn: ALTINCI BÖLÜM -> Özel Durumlar -> MADDE 24), hem bölüm hem madde başlığı olarak kullan
                    sub_title = madde_titles.get(i + 2, "")
                bolum_titles[i] = (
                    f"{bolum_header} - {sub_title}" if sub_title else bolum_header
                )

        return bolum_titles, madde_titles, consumed_indices

    def _parse_standard_mevzuat_lines(self, lines: List[str], paragraf_baslari: Iterable[int] = ()) -> List[MaddeItem]:
        """
        Standart Bölüm -> Madde -> Fıkra -> Bent yapısındaki mevzuatları ayrıştırır. `paragraf_baslari` girintiyle
        başlayan satırların sıralarıdır: fıkraları numara taşımayan maddelerde her paragraf ayrı fıkra olur.
        """
        paragraf_baslari = set(paragraf_baslari)
        numarasiz = False  # açık maddenin fıkraları numarasız mı
        bolum_titles, madde_titles, consumed_indices = self._lookahead_extract_titles(lines)

        maddeler: List[MaddeItem] = []
        current_bolum: str = "GENEL HÜKÜMLER"
        current_madde: Optional[MaddeItem] = None
        current_fikra: Optional[FikraItem] = None
        current_bent: Optional[BentItem] = None
        noktali_bent = False  # bentleri "a. …" biçiminde yazılmış madde

        for idx, line in enumerate(lines):
            if idx in consumed_indices:
                continue

            # 1. DURUM: BÖLÜM DEĞİŞİMİ
            if idx in bolum_titles:
                current_bolum = bolum_titles[idx]
                continue

            # 2. DURUM: YENİ MADDE BAŞLANGICI
            m_madde = MADDE_REGEX.match(line)
            if m_madde:
                raw_type, raw_num, remainder = m_madde.groups()
                madde_no, madde_id = _normalize_madde_no_and_id(
                    raw_type, raw_num, self.madde_prefix
                )
                madde_basligi = madde_titles.get(idx, "")

                current_madde = MaddeItem(
                    madde_id=madde_id,
                    bolum=current_bolum,
                    madde_no=madde_no,
                    madde_basligi=madde_basligi,
                )
                maddeler.append(current_madde)
                current_fikra = None
                current_bent = None
                noktali_bent = False

                remainder = remainder.strip()
                numarasiz = not FIKRA_REGEX.match(remainder)
                if remainder:
                    # Madde satırının devamında '(1) ...' fıkrası var mı kontrol et
                    m_inline_fikra = FIKRA_REGEX.match(remainder)
                    if m_inline_fikra:
                        f_no = int(m_inline_fikra.group(1))
                        f_text = m_inline_fikra.group(2).strip()
                        current_fikra = FikraItem(fikra_no=f_no, metin=f_text)
                        current_madde.fikralar.append(current_fikra)
                    elif remainder.startswith("(Ek:RG-") or remainder.startswith("(Değişik:RG-"):
                        # EK MADDE 1 – (Ek:RG-...) gibi satırlarda RG bilgisini sakla,
                        # bir sonraki satırdaki (1) geldiğinde onunla birleştir
                        current_fikra = FikraItem(
                            fikra_no=1, metin=remainder
                        )
                        current_madde.fikralar.append(current_fikra)
                    else:
                        # Fıkra numarası olmayan tek paragraflık madde
                        current_fikra = FikraItem(fikra_no=1, metin=remainder)
                        current_madde.fikralar.append(current_fikra)
                continue

            # Henüz bir madde başlamadıysa satırı atla
            if current_madde is None:
                continue

            # 3. DURUM: YENİ FIKRA BAŞLANGICI ^\((\d+)\)
            m_fikra = FIKRA_REGEX.match(line)
            if m_fikra and current_bent is not None and (noktali_bent or (numarasiz and (
                    m_fikra.group(1) == "1" or (current_bent.alt_bentler and _PARANTEZLI.match(current_bent.alt_bentler[0]))))):
                # Fıkraları numarasız maddede bent içindeki (1), (2) bendin alt sırasıdır
                current_bent.alt_bentler.append(line)
                continue
            if m_fikra:
                if len(current_madde.fikralar) <= 1:
                    numarasiz = False
                f_no = int(m_fikra.group(1))
                f_text = m_fikra.group(2).strip()

                # Eğer önceki satırda sadece '(Ek:RG-...)' tutucu fıkrası açılmışsa ve f_no == 1 ise birleştir
                if (
                    current_fikra is not None
                    and len(current_madde.fikralar) == 1
                    and current_fikra.fikra_no == 1
                    and f_no == 1
                    and current_fikra.metin.startswith("(")
                    and current_fikra.metin.endswith(")")
                ):
                    current_fikra.metin = f"{current_fikra.metin} {f_text}".strip()
                else:
                    current_fikra = FikraItem(fikra_no=f_no, metin=f_text)
                    current_madde.fikralar.append(current_fikra)

                current_bent = None
                continue

            # 4. DURUM: YENİ BENT BAŞLANGICI ^[a-zçğıöşü]\)
            m_bent = BENT_REGEX.match(line)
            if m_bent:
                b_letter = m_bent.group(1)
                b_text = (m_bent.group(2) or "").strip()

                if current_fikra is None:
                    current_fikra = FikraItem(fikra_no=1, metin="")
                    current_madde.fikralar.append(current_fikra)

                current_bent = BentItem(bent_no=b_letter, metin=b_text)
                current_fikra.bentler.append(current_bent)
                continue

            if numarasiz and idx in paragraf_baslari:
                m_nokta = _NOKTALI_BENT.match(line)
                sira = [b.bent_no for b in current_fikra.bentler] if current_fikra is not None else []
                if m_nokta and m_nokta.group(1) in ("a", *_SONRAKI_HARF.get(sira[-1] if sira else "", ())) and (noktali_bent or not sira):
                    if current_fikra is None:
                        current_fikra = FikraItem(fikra_no=1, metin="")
                        current_madde.fikralar.append(current_fikra)
                    noktali_bent = True
                    current_bent = BentItem(bent_no=m_nokta.group(1), metin=m_nokta.group(2).strip(), ayrac=".")
                    current_fikra.bentler.append(current_bent)
                    continue
                if not noktali_bent and _yeni_fikra_mi(line, current_madde, current_fikra, current_bent):
                    current_fikra = FikraItem(fikra_no=len(current_madde.fikralar) + 1, metin=line)
                    current_madde.fikralar.append(current_fikra)
                    current_bent = None
                    continue

            # 5. DURUM: ALT BENT BAŞLANGICI ^(\d+)\) (Örn: 1), 2), 3))
            m_alt_bent = ALT_BENT_REGEX.match(line)
            if m_alt_bent and current_bent is not None:
                ab_text = m_alt_bent.group(2).strip()
                current_bent.alt_bentler.append(ab_text)
                continue

            # 6. DURUM: KIRIK SATIR SONU / METİN DEVAMI BİRLEŞTİRME
            if current_bent is not None:
                if current_bent.alt_bentler:
                    current_bent.alt_bentler[-1] = _join_continuation(
                        current_bent.alt_bentler[-1], line
                    )
                else:
                    current_bent.metin = _join_continuation(current_bent.metin, line)
            elif current_fikra is not None:
                current_fikra.metin = _join_continuation(current_fikra.metin, line)
            else:
                current_fikra = FikraItem(fikra_no=1, metin=line)
                current_madde.fikralar.append(current_fikra)

        return maddeler

    def _parse_ders_sayimi_lines(self, lines: List[str]) -> List[MaddeItem]:
        """
        Ders sayımı esasları belgesindeki (1)..(6) numaralı esasları
        Madde 1..Madde 6 yapısına ayrıştırır.
        """
        titles_map = {
            1: "Kapsam ve Uygulama Alanı",
            2: "Önceki Yükseköğretim Kurumunda Alınan Derslerin Sayımı",
            3: "İntibak İşlemlerinin Yürütülmesi",
            4: "Sayılan Derslerin Not Çizelgesinde (Transkript) Gösterimi",
            5: "Genel Not Ortalamasına Katılma ve Not Dönüşüm Esasları",
            6: "Ders Sayımı Yapılamayacak Programlar ve İstisnalar",
        }
        maddeler: List[MaddeItem] = []
        current_madde: Optional[MaddeItem] = None
        current_fikra: Optional[FikraItem] = None
        current_bent: Optional[BentItem] = None

        for line in lines:
            if line.startswith("*13.1.2015") or line.startswith("12.05.2020"):
                continue
            m_main = FIKRA_REGEX.match(line)
            if m_main:
                num = int(m_main.group(1))
                text = m_main.group(2).strip()
                current_madde = MaddeItem(
                    madde_id=f"madde:{self.madde_prefix}_m{num}",
                    bolum="BİRİNCİ BÖLÜM - Ders Sayımı ve İntibak Esasları",
                    madde_no=f"Madde {num}",
                    madde_basligi=titles_map.get(num, f"Ders Sayımı Esası {num}"),
                )
                current_fikra = FikraItem(fikra_no=1, metin=text)
                current_madde.fikralar.append(current_fikra)
                maddeler.append(current_madde)
                current_bent = None
                continue

            if current_madde is None:
                continue

            m_paren_bent = re.match(r"^\(([a-zçğıöşü])\)\s*(.*)$", line)
            m_std_bent = BENT_REGEX.match(line)
            if m_paren_bent or m_std_bent:
                b_letter = m_paren_bent.group(1) if m_paren_bent else m_std_bent.group(1)
                b_text = (m_paren_bent.group(2) if m_paren_bent else (m_std_bent.group(2) or "")).strip()
                current_bent = BentItem(bent_no=b_letter, metin=b_text)
                current_fikra.bentler.append(current_bent)
                continue

            if current_bent is not None:
                current_bent.metin = _join_continuation(current_bent.metin, line)
            elif current_fikra is not None:
                current_fikra.metin = _join_continuation(current_fikra.metin, line)

        return maddeler

    def _parse_cevrimici_sinav_lines(self, lines: List[str]) -> List[MaddeItem]:
        """
        Çevrim içi sınav esasları belgesini 7 yapısal maddeye ayrıştırır.
        """
        section_map = {
            "Amaç": ("BİRİNCİ BÖLÜM - Genel Hükümler", "Amaç"),
            "Kapsam": ("BİRİNCİ BÖLÜM - Genel Hükümler", "Kapsam"),
            "Tanımlar": ("BİRİNCİ BÖLÜM - Genel Hükümler", "Tanımlar"),
            "Çevrim içi (online) sınav ortamı": (
                "İKİNCİ BÖLÜM - Sınav Ortamı ve Uygulama Kuralları",
                "Çevrim İçi (Online) Sınav Ortamı",
            ),
            "Çevrim içi (online) sınav uygulaması": (
                "İKİNCİ BÖLÜM - Sınav Ortamı ve Uygulama Kuralları",
                "Çevrim İçi (Online) Sınav Uygulama ve Güvenlik Kuralları",
            ),
            "Engelli öğrenciler için ek maddeler": (
                "ÜÇÜNCÜ BÖLÜM - Çeşitli ve Son Hükümler",
                "Engelli Öğrenciler İçin Akademik Uyarlama ve Ek Hükümler",
            ),
            "Diğer hükümler": (
                "ÜÇÜNCÜ BÖLÜM - Çeşitli ve Son Hükümler",
                "Diğer Hükümler ve Yürürlük",
            ),
        }
        maddeler: List[MaddeItem] = []
        current_madde: Optional[MaddeItem] = None
        current_fikra: Optional[FikraItem] = None
        madde_counter = 0

        for line in lines:
            if line in section_map:
                madde_counter += 1
                bolum, title = section_map[line]
                current_madde = MaddeItem(
                    madde_id=f"madde:{self.madde_prefix}_m{madde_counter}",
                    bolum=bolum,
                    madde_no=f"Madde {madde_counter}",
                    madde_basligi=title,
                )
                maddeler.append(current_madde)
                current_fikra = None
                continue

            if current_madde is None:
                continue

            m_num_rule = re.match(r"^(\d+)\.\s+(.*)$", line)
            if m_num_rule:
                f_no = int(m_num_rule.group(1))
                f_txt = m_num_rule.group(2).strip()
                current_fikra = FikraItem(fikra_no=f_no, metin=f_txt)
                current_madde.fikralar.append(current_fikra)
                continue

            if current_fikra is None:
                current_fikra = FikraItem(fikra_no=1, metin=line)
                current_madde.fikralar.append(current_fikra)
            else:
                current_fikra.metin = _join_continuation(current_fikra.metin, line)

        return maddeler

    def mulga_ayikla(self, maddeler: List[MaddeItem]) -> List[MaddeItem]:
        """
        Yürürlükten kaldırılmış (Mülga / İptal) ve içi boş maddeleri atar; başlığı dosyada bulunmayan
        maddelere kütüphane tanımındaki `baslik_duzeltmeleri` (madde_id -> başlık) uygulanır. Madde
        metinlerine hiçbir ekleme yapılmaz.
        """
        fallback_titles = self.metadata.get("baslik_duzeltmeleri") or {}
        result: List[MaddeItem] = []
        for m in maddeler:
            txt = m.tam_metin.strip()
            body = re.sub(r"^\(\d+\)\s*", "", txt)
            if not body:
                continue
            # Yalnızca parantez içi not taşıyan (Mülga / İptal) maddeler yürürlükte değildir
            remainder = body
            while True:
                stripped = re.sub(r"^\([^()]*(?:\([^()]*\)[^()]*)*\)\s*", "", remainder)
                if stripped == remainder:
                    break
                remainder = stripped
            if len(remainder.strip()) < 15:
                continue
            if not m.madde_basligi and m.madde_id in fallback_titles:
                m.madde_basligi = fallback_titles[m.madde_id]
            result.append(m)
        return result

    def _parse_senato_esaslari_lines(self, lines: List[str]) -> List[MaddeItem]:
        """
        'MADDE 1 -' etiketi kullanmayan, başlık ve paragraf esaslı Senato Uygulama
        Usul ve Esasları belgelerini (Örn: 04_azami_sureler_esaslari.pdf)
        veri kaybı olmadan standart Madde -> Fıkra şemasına dönüştürür.
        """
        # 1) Önce tek kelimelik satır kırılmalarını paragraf bazında birleştir
        section_headers = {
            "Uygulamalı Dersler:": (
                "İKİNCİ BÖLÜM - Uygulamalı Dersler",
                "Uygulamalı Dersler İçin Devam ve Uygulama Esasları",
            ),
            "Ek Süre:": (
                "ÜÇÜNCÜ BÖLÜM - Ek Süre ve Sınırsız Sınav Hakkı",
                "Ek Süre ve Sınırsız Sınav Hakkı Esasları",
            ),
            "Genel İlkeler:": (
                "DÖRDÜNCÜ BÖLÜM - Genel İlkeler ve Yürürlük",
                "Genel İlkeler, İntibak ve Yürürlük Hükümleri",
            ),
        }

        sections: List[Tuple[str, str, List[str]]] = []
        current_bolum = "BİRİNCİ BÖLÜM - Dayanak ve Ek Sınav Hakkı Esasları"
        current_title = "Azami Süre Sonunda Ek Sınav Hakkı ve Başvuru Esasları"
        current_paragraphs: List[str] = []
        buffer = ""

        for line in lines:
            if line in section_headers:
                if buffer:
                    current_paragraphs.append(buffer.strip())
                    buffer = ""
                if current_paragraphs:
                    sections.append((current_bolum, current_title, current_paragraphs))
                current_bolum, current_title = section_headers[line]
                current_paragraphs = []
                continue

            buffer = _join_continuation(buffer, line)
            # Cümle/paragraf bitişi: nokta veya noktalı virgül ile bitiyorsa paragrafı tamamla
            if line.endswith((".", ";", ":")):
                # Ancak '2021/8 sayılı' gibi olmayan gerçek cümle sonlarında paragrafı kapat
                current_paragraphs.append(buffer.strip())
                buffer = ""

        if buffer:
            current_paragraphs.append(buffer.strip())
        if current_paragraphs:
            sections.append((current_bolum, current_title, current_paragraphs))

        maddeler: List[MaddeItem] = []
        for idx, (bolum, title, paragraphs) in enumerate(sections, start=1):
            madde_item = MaddeItem(
                madde_id=f"madde:{self.madde_prefix}_m{idx}",
                bolum=bolum,
                madde_no=f"Madde {idx}",
                madde_basligi=title,
                fikralar=[
                    FikraItem(fikra_no=f_idx, metin=p_text)
                    for f_idx, p_text in enumerate(paragraphs, start=1)
                ],
            )
            maddeler.append(madde_item)

        return maddeler
