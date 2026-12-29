"""
Şartname ayrıştırıcı (src/sartname/parser.py).

PDF / DOCX / TXT dosyasını satırlara, satırları numaralı maddelere çevirir. Teknik, idari ve özel
şartnamelerle sözleşme tasarılarında kullanılan yaygın biçimleri tanır:
    "Madde 5 - Teminat", "5.1. ...", "3. TEKNİK ÖZELLİKLER", "3.2.1 ..."

Satır başındaki her sayı madde numarası değildir ("2.5 GHz", "12.05.2026 tarihinde", iç listeler).
Bu yüzden bütün numaralara birlikte bakılır ve en tutarlı dizi seçilir (`_sirali_numaralar`); dizide olmayan
satır içinde bulunduğu maddenin metnine eklenir. Hiçbir satır sessizce atılmaz (tekrarlanan sayfa
üst/alt bilgileri, sayfa numaraları ve içindekiler satırları hariç).
"""

from __future__ import annotations

import re
import threading
import zipfile
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

import pymupdf
from docx import Document as DocxDocument
from docx.oxml.ns import qn
from docx.text.paragraph import Paragraph

from src.sartname.isler import IslemHatasi

DESTEKLENEN_UZANTILAR = (".pdf", ".docx", ".txt")
MAX_SAYFA = 600
MAX_ACILMIS_DOCX = 200 * 1024 * 1024  # sıkıştırılmış dosyanın açılmış boyut sınırı
# Numarasız belgede metin bu uzunlukta parçalara bölünür
PARCA_KARAKTER = 1200


class SartnameOkunamadi(IslemHatasi):
    """Dosya okunamadı; mesaj kullanıcıya gösterilir."""


@dataclass
class Satir:
    metin: str
    sayfa: Optional[int] = None
    paragraf: bool = False  # Word paragrafı: önceki satırın devamı değildir
    no: str = ""  # madde kodu belgede ayrı sütundaysa (iki dilli FIA belgeleri)
    baslik: str = ""  # kodlu belgede başlık satırı: "bolum" ya da "alt"


# ---------------------------------------------------------------------------
# Dosyadan satırlara
# ---------------------------------------------------------------------------
_SAYFA_NO = re.compile(r"^(?:sayfa\s*:?\s*)?[-–]?\s*\d{1,4}\s*(?:[/|]\s*\d{1,4})?\s*[-–]?$", re.IGNORECASE)
# "Sayfa No : Sayfa 6 / 19": üst bilgi tablosu sayfa kenarından taşsa da madde metni değildir
_SAYFA_ETIKETI = re.compile(r"^(?:sayfa\s*(?:no)?\s*[:.]?\s*){1,2}\d{1,4}\s*/\s*\d{1,4}$", re.IGNORECASE)
_ICINDEKILER = re.compile(r"(?:\.{4,}|…{2,}|(?:\. ){4,}|_{4,})\s*\d{1,4}$")


def _duzelt(metin: str) -> str:
    metin = re.sub(r"[\ue000-\uf8ff]", "•", metin.replace("\xa0", " ").replace("\xad", ""))
    return re.sub(r"\s+", " ", metin).strip()


# PyMuPDF aynı anda birden çok iş parçacığından kullanılamaz
_PDF_KILIDI = threading.Lock()


@contextmanager
def _pdf_ac(yol: Path) -> Iterator[Any]:
    # Dosya belleğe okunur: işlem sürerken Windows'ta dosya kilitli kalıp silmeyi engellemesin
    icerik = yol.read_bytes()
    with _PDF_KILIDI:
        try:
            doc = pymupdf.open(stream=icerik, filetype="pdf")
        except Exception as exc:  # noqa: BLE001 - kütüphane hatası kullanıcı mesajına çevrilir
            raise SartnameOkunamadi("PDF açılamadı; dosya bozuk olabilir.") from exc
        with doc:
            if doc.needs_pass:
                raise SartnameOkunamadi("PDF parolalı. Parolasını kaldırıp yeniden yükleyin.")
            if doc.page_count > MAX_SAYFA:
                raise SartnameOkunamadi(f"Belge çok uzun (en fazla {MAX_SAYFA} sayfa).")
            yield doc


def metinsiz_sayfalar(yol: Path) -> List[int]:
    """Metni olmayan ve büyük bölümü resim olan (taranmış) sayfaların numaraları."""
    sayfalar = []
    with _pdf_ac(yol) as doc:
        for no, sayfa in enumerate(doc, start=1):
            if len(re.findall(r"\w", sayfa.get_text())) >= 30:
                continue
            alan = sum(abs(pymupdf.Rect(r["bbox"]) & sayfa.rect) for r in sayfa.get_image_info())
            if alan >= 0.4 * abs(sayfa.rect):
                sayfalar.append(no)
    return sayfalar


def sayfa_goruntusu(yol: Path, no: int) -> bytes:
    """Sayfanın OCR için JPEG görüntüsü: 200 dpi, çok büyük sayfada uzun kenar 3000 piksel."""
    with _pdf_ac(yol) as doc:
        sayfa = doc[no - 1]
        olcek = min(200 / 72, 3000 / max(sayfa.rect.width, sayfa.rect.height))
        return sayfa.get_pixmap(matrix=pymupdf.Matrix(olcek, olcek)).tobytes("jpeg", jpg_quality=88)


# ---------------------------------------------------------------------------
# İki dilli, sütunlu FIA belgeleri (Appendix J: "madde kodu | Fransızca | İngilizce")
# ---------------------------------------------------------------------------
_FIA_KOD = re.compile(r"^\d{2,3}(?:-[0-9a-zçéèêàô]{1,6}){1,2}$", re.IGNORECASE)


def _fia_satirlari(doc: Any) -> List[Satir]:
    """
    Kodları sol sütunda, İngilizcesi sağ sütunda duran belgenin İngilizce satırları; böyle bir belge değilse [].
    Satırın `no` alanı madde kodudur ("603-b1"). Kalın satırlar başlıktır: ortadaki "FR / EN" bölüm başlığı,
    sağ sütundaki alt başlık. Çizimler ve yalnızca çizimin adını yazan satırlar alınmaz.
    """
    if sum(bool(_FIA_KOD.match(s.strip())) for sayfa in doc for s in sayfa.get_text().split("\n")) < 5:
        return []
    sayfalar = []
    kod_sayisi = eslesen = 0
    for no, sayfa in enumerate(doc, start=1):
        g, y = sayfa.rect.width, sayfa.rect.height
        sozluk = sayfa.get_text("dict", flags=_METIN)
        kelimeler = sorted(sayfa.get_text("words"), key=lambda k: k[0])
        sag_ustler = [ln["bbox"][1] for b in sozluk["blocks"] for ln in b.get("lines", []) if ln["bbox"][0] > 0.55 * g]
        satirlar = []  # (üst, sol oran, sağ oran, kalın mı, metin)
        for blok in sozluk["blocks"]:
            for ln in blok.get("lines", []):
                metin = _duzelt("".join(s.get("text", "") for s in ln.get("spans", [])))
                x0, y0, x1, _ = ln["bbox"]
                if metin and 0.07 * y < y0 < 0.89 * y:
                    if x0 / g < 0.25 and x1 / g > 0.58 and not any(abs(u - y0) < 3 for u in sag_ustler):
                        # PDF bazen iki sütunu tek satırda tutar; sağ yarı kelime konumlarından alınır
                        orta = (y0 + ln["bbox"][3]) / 2
                        sag_k = [k for k in kelimeler if k[1] < orta < k[3] and k[0] > 0.565 * g]
                        if sag_k:
                            satirlar.append((y0, sag_k[0][0] / g, x1 / g, False, _duzelt(" ".join(k[4] for k in sag_k))))
                            x1 = 0.56 * g
                    satirlar.append((y0, x0 / g, x1 / g, all(s["flags"] & 16 for s in ln["spans"] if s["text"].strip()), metin))
        satirlar.sort(key=lambda s: (s[0], s[1]))
        kodlar = [s for s in satirlar if s[1] < 0.12 and _FIA_KOD.match(s[4])]
        kod_sayisi += len(kodlar)
        eslesen += sum(any(abs(s[0] - k[0]) < 3 and 0.17 < s[1] < 0.3 for s in satirlar)
                       and any(abs(s[0] - k[0]) < 3 and 0.55 < s[1] < 0.62 for s in satirlar) for k in kodlar)
        sayfalar.append((no, satirlar, kodlar))
    if kod_sayisi < 5 or eslesen < 0.5 * kod_sayisi:
        return []

    sonuc: List[Satir] = []
    acik = ""
    for no, satirlar, kodlar in sayfalar:
        for ust, sol, sag, kalin, metin in satirlar:
            if sol < 0.12:
                continue
            # Birkaç piksel kayık duran satır kendi kodundan önce gelmesin
            ustteki = [k[4] for k in kodlar if k[0] <= ust + 3]
            acik = ustteki[-1] if ustteki else acik
            if not acik:
                continue
            ortada = 0.25 < sol < 0.55 and sag > 0.58  # iki sütunu birden kaplayan satır (Fransızca sütun 0,57'de biter)
            if ortada and re.match(r"(?:Dessin|Drawing)\b", metin):
                continue
            if ortada and " / " in metin:
                metin = metin.rsplit(" / ", 1)[1]
            if ortada or sol >= 0.55:
                sonuc.append(Satir(metin, no, no=acik, baslik=("bolum" if ortada else "alt") if kalin else ""))
        if kodlar:
            acik = kodlar[-1][4]
    return sonuc


def _kodlu_maddeler(satirlar: List[Satir]) -> List[Dict[str, Any]]:
    """Kodu belgede hazır yazan satırlardan (`Satir.no`) madde listesi."""
    maddeler: List[Dict[str, Any]] = []
    bolum = baslik = ""
    for s in satirlar:
        yeni = not maddeler or maddeler[-1]["no"] != s.no
        if s.baslik == "bolum" and yeni:
            bolum, baslik = s.metin, ""
        elif s.baslik == "alt" and yeni:
            baslik = s.metin
        if yeni:
            # Başlık satırı da kayıt açar; altında metin yoksa sonda ayıklanır
            maddeler.append({"no": s.no, "bolum": bolum, "baslik": baslik, "metin": "" if s.baslik else s.metin, "sayfa": s.sayfa})
        elif not maddeler[-1]["metin"]:
            maddeler[-1]["metin"] = s.metin
        else:
            maddeler[-1]["metin"] += ("\n" if _BENT.match(s.metin) else " ") + s.metin
    return [{"id": f"m{i}", **m} for i, m in enumerate((m for m in maddeler if m["metin"]), start=1)]


_METIN = pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES  # resimler belleğe alınmaz
_Parca = Tuple[float, float, float, float, str]  # (üst, alt, sol, sağ, metin)


def _hizala(parcalar: List[_Parca]) -> List[List[_Parca]]:
    """Aynı hizadaki parçalar (madde numarası + metni, tablo hücreleri) tek satırda birleşir."""
    gruplar: List[List[_Parca]] = []
    for p in sorted(parcalar, key=lambda p: ((p[0] + p[1]) / 2, p[2])):
        if gruplar:
            ilk = gruplar[-1][0]
            if abs((p[0] + p[1]) / 2 - (ilk[0] + ilk[1]) / 2) < 0.4 * min(p[1] - p[0], ilk[1] - ilk[0]):
                gruplar[-1].append(p)
                continue
        gruplar.append([p])
    return gruplar


def _iki_sutunlu_sayfalar(ham: List[Tuple[List[_Parca], float, float]]) -> Dict[int, float]:
    """
    Gazete gibi iki sütunlu sayfalar {sayfa: sütun arası}. Tablolarla karışmasın diye her iki sütunda da madde
    numaraları aranır; yalnızca bir yanı numaralı belge (tablo, yan yana iki dil) iki sütunlu sayılmaz.
    """
    sonuc: Dict[int, float] = {}
    sol_no = sag_no = 0
    for no, (parcalar, g, y) in enumerate(ham, start=1):
        govde = [p for p in parcalar if 0.08 * y < p[0] < 0.92 * y]
        if len(govde) < 24:
            continue
        ara = min((g * k / 100 for k in range(43, 58)), key=lambda x: (sum(p[2] < x < p[3] for p in govde), abs(x - g / 2)))
        sol, sag = [p for p in govde if p[3] <= ara], [p for p in govde if p[2] >= ara]
        if min(len(sol), len(sag)) < 8 or len(govde) - len(sol) - len(sag) > 0.12 * len(govde):
            continue
        sonuc[no] = ara
        numara = lambda ps: sum(bool(_COKLU.match(_duzelt(p[4])) or _COKLU_YALNIZ.match(_duzelt(p[4]))) for p in ps)  # noqa: E731
        sol_no += numara(sol)
        sag_no += numara(sag)
    return sonuc if min(sol_no, sag_no) >= 8 and min(sol_no, sag_no) >= 0.3 * max(sol_no, sag_no) else {}


def _bolgeler(parcalar: List[_Parca], ara: float) -> Iterator[List[_Parca]]:
    """İki sütunlu sayfanın okuma sırası: önce sol, sonra sağ sütun; iki sütunu kaplayan satır ikisini de keser."""
    sol: List[_Parca] = []
    sag: List[_Parca] = []
    for p in sorted(parcalar, key=lambda p: p[0]):
        if p[2] < ara < p[3]:
            yield from (sol, sag, [p])
            sol, sag = [], []
        else:
            (sol if p[3] <= ara else sag).append(p)
    yield from (sol, sag)


def _pdf_satirlari(yol: Path, ocr: Dict[int, List[str]]) -> List[Satir]:
    """ocr: {sayfa: satırlar}; bu sayfaların metni PDF yerine buradan alınır."""
    with _pdf_ac(yol) as doc:
        if not ocr and (kodlu := _fia_satirlari(doc)):
            return kodlu
        ham: List[Tuple[List[_Parca], float, float]] = []  # (parçalar, genişlik, yükseklik)
        for sayfa_no, sayfa in enumerate(doc, start=1):
            parcalar = []
            for blok in [] if sayfa_no in ocr else sayfa.get_text("dict", flags=_METIN)["blocks"]:
                for ln in blok.get("lines", []):
                    metin = "".join(s.get("text", "") for s in ln.get("spans", []))
                    if metin.strip():
                        x0, y0, x1, y1 = ln["bbox"]
                        parcalar.append((y0, y1, x0, x1, metin))
            ham.append((parcalar, sayfa.rect.width, sayfa.rect.height))
    sutunlu = _iki_sutunlu_sayfalar(ham)
    sayfalar: List[List[Tuple[str, bool]]] = []  # (metin, sayfa kenarında mı)
    for sayfa_no, (parcalar, _, yukseklik) in enumerate(ham, start=1):
        if sayfa_no in ocr:
            okunan = ocr[sayfa_no]
            sayfalar.append([(m, i < 2 or i >= len(okunan) - 2) for i, m in enumerate(okunan)])
            continue
        satirlar = []
        for bolge in _bolgeler(parcalar, sutunlu[sayfa_no]) if sayfa_no in sutunlu else [parcalar]:
            for g in _hizala(bolge):
                metin = _duzelt(" ".join(p[4] for p in sorted(g, key=lambda p: p[2])))
                kenar = g[0][1] < yukseklik * 0.12 or g[0][0] > yukseklik * 0.88
                if metin:
                    satirlar.append((metin, kenar))
        sayfalar.append(satirlar)

    # Sayfa kenarında, sayfaların en az yarısında tekrarlanan satırlar üst/alt bilgidir
    def anahtar(m: str) -> str:
        return re.sub(r"\d+", "#", m)

    sayac = Counter(a for s in sayfalar for a in {anahtar(m) for m, kenar in s if kenar})
    esik = max(2, len(sayfalar) / 2)
    tekrar = {a for a, n in sayac.items() if n >= esik}
    return [
        Satir(m, no, no in ocr)
        for no, s in enumerate(sayfalar, start=1)
        for m, kenar in s
        if not (_SAYFA_ETIKETI.match(m) or (kenar and (anahtar(m) in tekrar or _SAYFA_NO.match(m))))
    ]


def _harf(n: int) -> str:
    s = ""
    while n > 0:
        n, k = divmod(n - 1, 26)
        s = chr(97 + k) + s
    return s


def _roma(n: int) -> str:
    s = ""
    for d, r in ((1000, "m"), (900, "cm"), (500, "d"), (400, "cd"), (100, "c"), (90, "xc"), (50, "l"),
                 (40, "xl"), (10, "x"), (9, "ix"), (5, "v"), (4, "iv"), (1, "i")):
        while n >= d:
            s, n = s + r, n - d
    return s


class _WordNumaralari:
    """Word'ün otomatik numaralandırmasını hesaplar; bu numaralar paragraf metninde yer almaz."""

    def __init__(self, doc: Any) -> None:
        self.duzeyler: Dict[str, Dict[int, Dict[str, Any]]] = {}
        self.numaralar: Dict[str, Tuple[str, Dict[int, int]]] = {}
        self.sayaclar: Dict[str, Dict[int, int]] = {}
        self.gorulen: set = set()
        self.stiller = {s.style_id: s.element for s in doc.styles}
        kok = next((r.target_part.element for r in doc.part.rels.values()
                    if r.reltype.endswith("/numbering") and hasattr(r.target_part, "element")), None)
        if kok is None:
            return
        for a in kok.findall(qn("w:abstractNum")):
            duzey = {}
            for lvl in a.findall(qn("w:lvl")):
                deger = lambda ad, vars_: (lvl.find(qn(ad)).get(qn("w:val")) if lvl.find(qn(ad)) is not None else vars_)  # noqa: E731,B023
                duzey[int(lvl.get(qn("w:ilvl")))] = {
                    "bas": int(deger("w:start", "1") or 1), "bicim": deger("w:numFmt", "decimal"),
                    "metin": deger("w:lvlText", "") or "", "stil": deger("w:pStyle", None),
                }
            self.duzeyler[a.get(qn("w:abstractNumId"))] = duzey
        for n in kok.findall(qn("w:num")):
            ust = {}
            for o in n.findall(qn("w:lvlOverride")):
                b = o.find(qn("w:startOverride"))
                if b is not None:
                    ust[int(o.get(qn("w:ilvl")))] = int(b.get(qn("w:val")))
            self.numaralar[n.get(qn("w:numId"))] = (n.find(qn("w:abstractNumId")).get(qn("w:val")), ust)

    def _num_pr(self, p: Any) -> Tuple[Optional[str], Optional[int], Optional[str]]:
        """(numId, düzey, numarayı veren stil): önce paragrafın kendisi, sonra stil zinciri."""
        def oku(el: Any) -> Tuple[Optional[str], Optional[int]]:
            ppr = el.find(qn("w:pPr"))
            npr = ppr.find(qn("w:numPr")) if ppr is not None else None
            if npr is None:
                return None, None
            nid, lv = npr.find(qn("w:numId")), npr.find(qn("w:ilvl"))
            return (nid.get(qn("w:val")) if nid is not None else None,
                    int(lv.get(qn("w:val"))) if lv is not None else None)

        num, duzey = oku(p)
        if num is not None:
            return num, duzey, None
        ppr = p.find(qn("w:pPr"))
        st = ppr.find(qn("w:pStyle")) if ppr is not None else None
        sid = st.get(qn("w:val")) if st is not None else None
        for _ in range(10):
            el = self.stiller.get(sid)
            if el is None:
                break
            num, d = oku(el)
            duzey = d if duzey is None else duzey
            if num is not None:
                return num, duzey, sid
            ust = el.find(qn("w:basedOn"))
            sid = ust.get(qn("w:val")) if ust is not None else None
        return None, None, None

    def etiket(self, p: Any) -> str:
        num, duzey, stil = self._num_pr(p)
        if not num or num == "0" or num not in self.numaralar:
            return ""
        soyut, ust = self.numaralar[num]
        duzeyler = self.duzeyler.get(soyut) or {}
        if duzey is None:
            duzey = next((i for i, d in duzeyler.items() if stil and d["stil"] == stil), 0)
        tanim = duzeyler.get(duzey)
        if not tanim or tanim["bicim"] == "none":
            return ""
        if tanim["bicim"] == "bullet":
            return "•"
        sayac = self.sayaclar.setdefault(soyut, {})
        if num not in self.gorulen:
            self.gorulen.add(num)
            for i, b in ust.items():
                sayac[i] = b - 1
        for i in range(duzey):
            sayac.setdefault(i, duzeyler.get(i, {}).get("bas", 1))
        sayac[duzey] = sayac.get(duzey, tanim["bas"] - 1) + 1
        for i in [i for i in sayac if i > duzey]:
            del sayac[i]

        def yaz(m: "re.Match[str]") -> str:
            i = int(m.group(1)) - 1
            n = sayac.get(i, 1)
            bicim = duzeyler.get(i, {}).get("bicim", "decimal")
            if bicim.endswith("Letter"):
                return _harf(n).upper() if bicim.startswith("upper") else _harf(n)
            if bicim.endswith("Roman"):
                return _roma(n).upper() if bicim.startswith("upper") else _roma(n)
            return str(n)

        return re.sub(r"%(\d)", yaz, tanim["metin"]).strip()


def _docx_satirlari(yol: Path) -> List[Satir]:
    try:
        with zipfile.ZipFile(yol) as z:
            if sum(i.file_size for i in z.infolist()) > MAX_ACILMIS_DOCX:
                raise SartnameOkunamadi("Word dosyası çok büyük.")
        doc = DocxDocument(str(yol))
        numaralar = _WordNumaralari(doc)
    except SartnameOkunamadi:
        raise
    except Exception as exc:  # noqa: BLE001
        raise SartnameOkunamadi("Word dosyası açılamadı; dosya bozuk veya parolalı olabilir.") from exc

    def paragraf(p: Any) -> str:
        par = Paragraph(p, doc)
        ppr = p.find(qn("w:pPr"))
        st = ppr.find(qn("w:pStyle")) if ppr is not None else None
        ad = numaralar.stiller.get(st.get(qn("w:val"))) if st is not None else None
        ad_el = ad.find(qn("w:name")) if ad is not None else None
        if ad_el is not None and (ad_el.get(qn("w:val")) or "").lower().startswith("toc "):
            return ""  # içindekiler tablosu
        metin = _duzelt(par.text)
        return f"{numaralar.etiket(p)} {metin}".strip() if metin else ""

    def gez(kap: Any) -> Iterator[str]:
        for el in kap:
            if el.tag == qn("w:p"):
                yield paragraf(el)
            elif el.tag == qn("w:tbl"):
                for tr in el.iter(qn("w:tr")):
                    hucreler = [" ".join(filter(None, (paragraf(p) for p in tc.iter(qn("w:p")))))
                                for tc in tr.findall(qn("w:tc"))]
                    yield " | ".join(h for h in hucreler if h)
            elif el.tag == qn("w:sdt"):
                icerik = el.find(qn("w:sdtContent"))
                if icerik is not None:
                    yield from gez(icerik)

    return [Satir(m, None, True) for m in gez(doc.element.body) if m]


def _txt_satirlari(yol: Path) -> List[Satir]:
    ham = yol.read_bytes()
    try:
        metin = ham.decode("utf-8-sig")
    except UnicodeDecodeError:
        metin = ham.decode("cp1254", errors="replace")
    return [Satir(m, None, True) for m in map(_duzelt, metin.splitlines()) if m]


def satirlari_oku(yol: Path, ocr: Optional[Dict[int, List[str]]] = None) -> List[Satir]:
    """Belgenin satırları. ocr: taranmış PDF sayfalarının önceden okunmuş metni (src/sartname/ocr.py)."""
    uzanti = yol.suffix.lower()
    if uzanti == ".pdf":
        satirlar = _pdf_satirlari(yol, ocr or {})
    elif uzanti == ".docx":
        satirlar = _docx_satirlari(yol)
    elif uzanti == ".txt":
        satirlar = _txt_satirlari(yol)
    else:
        raise SartnameOkunamadi("Yalnızca PDF, Word (.docx) ve metin (.txt) dosyaları yüklenebilir.")
    satirlar = [s for s in satirlar if not _ICINDEKILER.search(s.metin)]
    if sum(len(s.metin) for s in satirlar) < 80:
        raise SartnameOkunamadi("Belgede okunabilir metin bulunamadı.")
    return satirlar


# ---------------------------------------------------------------------------
# Satırlardan maddelere
# ---------------------------------------------------------------------------
_MADDE = re.compile(r"^[Mm][Aa][Dd][Dd][Ee]\s*(\d{1,3}(?:\.\d{1,3})*)\s*(?:[-–—.:)]+\s*|\s+(?=[A-ZÇĞİÖŞÜ])|$)(.*)$")
_COKLU = re.compile(r"^(\d{1,3}(?:\.\d{1,3}){1,5})(?:\s*[.)\-–:|]+\s*|\s+)(?=[^\d\s])(.*)$")
# Metni rakamla başlayan madde ("8.2.1.1. 32-bit işlemci"): numaranın noktayla bitmesi gerekir; "15.10. 2026" tarihtir
_COKLU_RAKAM = re.compile(r"^(\d{1,3}(?:\.\d{1,3}){1,5})\.\s+(?!(?:19|20)\d{2}\b)(\d.*[^\W\d_].*)$")
_COKLU_YALNIZ = re.compile(r"^(\d{1,3}(?:\.\d{1,3}){1,5})\.?$")
_TEKLI = re.compile(r"^(\d{1,3})\s*[.)\-–]+\s*(?=[^\d\s])(.*)$")
_BIRIM = re.compile(
    r"^(?:%|\"|''|”|°|[GMkK]?Hz\b|[KMGT]B\b|[km]?W\b|k?VA\b|V\b|A\b|[mck]?m[²³23]?\b|kg\b|gr?\b|lt?\b|inç\b|inch\b|"
    r"TL\b|adet\b|gün\b|ay\b|yıl\b|saat\b|kat\b|bar\b|[Mm]ilyon\b)"
)
_BENT = re.compile(r"^(?:[a-zçğıöşü]{1,2}\)|[a-zçğıöşü]\.\s|\(?[ivx]+\)|\(\d+\)|[•\-–*▪●○]\s?|\d{1,2}[.)]\s)")
_KUCUK_KELIME = {"ve", "ile", "veya", "için", "ya", "da", "de"}


def _baslik_mi(metin: str, madde_bicimi: bool, sonraki_yeni: bool) -> bool:
    if not metin or len(metin) > 100 or metin[-1] in ".;,:" or "|" in metin:
        return False
    if madde_bicimi or sonraki_yeni:
        return len(metin.split()) <= 12
    harf = [c for c in metin if c.isalpha()]
    if harf and sum(c.isupper() for c in harf) / len(harf) > 0.7:
        return True
    kelimeler = [k for k in metin.split() if k[0].isalpha() and k.lower() not in _KUCUK_KELIME]
    return bool(kelimeler) and len(kelimeler) <= 8 and all(k[0].isupper() for k in kelimeler)


def _bolum_basligi_mi(metin: str) -> bool:
    harf = [c for c in metin if c.isalpha()]
    return len(harf) >= 4 and len(metin) <= 110 and metin[-1] not in ".;," and "|" not in metin and all(c.isupper() for c in harf)


# Harfle başlayan numara: "C3.5.1" (F1), "T14.10.1" / "EV 4.1.2" (Formula Student), "ARTICLE C3: ..."
_HARFLI = re.compile(r"^(?:(?:ARTICLE|Article|SECTION|Section)\s+)?([A-Z]{1,3})[\s.]?(\d{1,3}(?:\.\d{1,3})*)(?:\s*[.):\-–]+\s*|\s+|$)(.*)$")
# Kimlikli gereksinim: "REQ-001", "[SRS-NET-012]", "TR_15"
_KIMLIKLI = re.compile(r"^[\[(]?([A-Z][A-Z0-9]{1,9}(?:[-_][A-Z][A-Z0-9]{0,7}){0,3})[-_](\d{1,5})[\])]?(?:\s*[.:\-–|]+\s*|\s+|$)(.*)$")
HARFLI_EN_AZ = 8  # belgede bu kadar noktalı harfli numara varsa belge bu biçimi kullanıyor sayılır
ICINDEKILER_ARALIK = 3
_STANDARTLAR = {"ISO", "IEC", "EN", "TS", "DIN", "ASTM", "IEEE", "NFPA", "BS", "UL", "ANSI", "MIL-STD", "RAL"}
SIRA_PENCERE = 300


@dataclass
class _Aday:
    """Madde numarası olabilecek satır."""
    satir: int
    harf: str
    no: Tuple[int, ...]
    kalan: str
    tur: str  # "madde": "Madde 5", "tekli": "5.", "coklu": "5.1" ve harfli numaralar
    kimlik: str = ""  # kimlikli gereksinimde belgedeki yazım: "REQ-001"

    @property
    def anahtar(self) -> Tuple[Any, ...]:
        return (self.harf, *self.no)

    @property
    def yazi(self) -> str:
        return self.kimlik or self.harf + ".".join(map(str, self.no))


def _aday(i: int, satir: str, harfler: "set[str]") -> Optional[_Aday]:
    if harfler and (m := _KIMLIKLI.match(satir)) and m.group(1) in harfler:
        return _Aday(i, m.group(1), (int(m.group(2)),), m.group(3).strip(), "coklu", re.match(r"[\[(]?([\w-]+)", satir).group(1))  # type: ignore[union-attr]
    if harfler and (m := _HARFLI.match(satir)) and m.group(1) in harfler:
        no, kalan = tuple(map(int, m.group(2).split("."))), m.group(3).strip()
        if len(no) > 1 or kalan[:1].isupper():
            return _Aday(i, m.group(1), no, kalan, "coklu")
    tur = "madde"
    m = _MADDE.match(satir)
    if not m:
        tur = "coklu"
        m = _COKLU.match(satir) or _COKLU_RAKAM.match(satir) or _COKLU_YALNIZ.match(satir)
    if not m:
        tur, m = "tekli", _TEKLI.match(satir)
    if not m:
        return None
    parcalar = m.group(1).split(".")
    kalan = (m.group(2) if m.lastindex and m.lastindex > 1 else "").strip()
    if any(p.startswith("0") for p in parcalar) or (tur != "madde" and _BIRIM.match(kalan)):
        return None
    return _Aday(i, "", tuple(map(int, parcalar)), kalan, tur)


def _devam_mi(onceki: Tuple[int, ...], yeni: Tuple[int, ...]) -> bool:
    """yeni, onceki numaranın doğal devamı mı? Bir numara atlanmış olabilir (ör. silinmiş madde)."""
    n = len(yeni)
    if n > len(onceki) and yeni[: len(onceki)] == onceki:
        return all(p == 1 for p in yeni[len(onceki):])
    for k in range(min(n, len(onceki))):
        if yeni[k] != onceki[k]:
            return 0 < yeni[k] - onceki[k] <= 2 and all(p == 1 for p in yeni[k + 1:])
    return False


def _icindekiler(satirlar: List[Satir], adaylar: List[_Aday]) -> "set[int]":
    """
    Noktasız içindekiler listesinin satırları: art arda gelen, çoğu ileride aynı numara ve adla yeniden geçen başlıklar.
    """
    def ad(a: _Aday) -> str:
        return re.sub(r"\W", "", re.sub(r"\s*\d{1,4}$", "", a.kalan)).lower()[:30]

    son: Dict[Tuple[Any, ...], List[Tuple[int, str]]] = {}
    for a in adaylar:
        son.setdefault(a.anahtar, []).append((a.satir, ad(a)))

    def yineleniyor(a: _Aday) -> bool:
        x = ad(a)
        return len(x) >= 3 and any(s > a.satir and len(y) >= 3 and (y.startswith(x) or x.startswith(y)) for s, y in son[a.anahtar])

    atla: "set[int]" = set()
    blok: List[_Aday] = []
    for a in [*adaylar, None]:
        if a is not None and (not blok or a.satir - blok[-1].satir <= ICINDEKILER_ARALIK):
            blok.append(a)
            continue
        # Asıl metin listenin hemen ardından gelebilir: blok, yinelenen son satırda biter
        tekrar = [yineleniyor(b) for b in blok]
        while tekrar and not tekrar[-1]:
            tekrar.pop()
        if tekrar:
            bitisik = blok[len(tekrar) - 1].satir - blok[0].satir == len(tekrar) - 1
            if sum(tekrar) >= 0.6 * len(tekrar) and (len(tekrar) >= 5 or (len(tekrar) >= 2 and bitisik and all(tekrar))):
                atla |= set(range(blok[0].satir, blok[len(tekrar) - 1].satir + 1))
        blok = [a] if a is not None else []
    return atla


def _sirali_numaralar(satirlar: List[Satir]) -> Tuple[Dict[int, _Aday], "set[int]"]:
    """
    Belgenin gerçek madde numaraları {satır: aday} ve atlanacak içindekiler satırları.

    Satır başındaki her sayı madde numarası değildir. Karar satır satır verilmez: bütün adaylardan toplam puanı en
    yüksek dizi seçilir. Doğal sırayla giden numara puan kazandırır; ileri atlama, başa dönme ve harf değişikliği
    puan kaybettirir. Böylece tek bir yanıltıcı sayı sonraki maddeleri kaybettirmez, numara atlayan belge de okunur.
    """
    harf_sayisi = Counter(m.group(1) for s in satirlar if (m := _HARFLI.match(s.metin)) and "." in m.group(2))
    harfler = {h for h, n in harf_sayisi.items() if n >= 2} if sum(harf_sayisi.values()) >= HARFLI_EN_AZ else set()
    # "DIN-931" gibi standart adları kimlik sayılmaz
    kimlik_sayisi = Counter(m.group(1) for s in satirlar if (m := _KIMLIKLI.match(s.metin)) and m.group(1) not in _STANDARTLAR)
    harfler |= {k for k, n in kimlik_sayisi.items() if n >= HARFLI_EN_AZ}
    adaylar = [a for i, s in enumerate(satirlar) if (a := _aday(i, s.metin, harfler))]
    harfli = sum(bool(a.harf) for a in adaylar)
    coklu = sum(a.tur == "coklu" and not a.harf for a in adaylar)
    maddeli = sum(a.tur == "madde" for a in adaylar)
    if harfli >= max(HARFLI_EN_AZ, 2 * coklu):  # harfsiz numara yalnızca eklerde ("APPENDIX C1 / 1.1 ...") geçerli
        adaylar = [a for a in adaylar if a.harf or (a.tur == "coklu" and a.kalan[:1].isupper())]
    elif maddeli >= 3 and maddeli >= 0.2 * coklu:
        adaylar = [a for a in adaylar if a.tur != "tekli"]  # "Madde N" kullanan belgede "1." biçimi iç listedir
    elif coklu >= HARFLI_EN_AZ:
        adaylar = [a for a in adaylar if a.tur != "tekli" or not re.match(r"\d+\s*\)", satirlar[a.satir].metin)]  # "3)" iç listedir
    atla = _icindekiler(satirlar, adaylar)
    adaylar = [a for a in adaylar if a.satir not in atla]
    if not adaylar:
        return {}, atla

    def baslik_ardinda(a: _Aday) -> bool:
        return a.satir > 0 and a.satir - 1 not in atla and _bolum_basligi_mi(satirlar[a.satir - 1].metin)

    def bedel(o: _Aday, y: _Aday, alti_var: bool) -> Optional[float]:
        if o.harf != y.harf:
            return 0.5 if y.no[0] == 1 or all(p == 1 for p in y.no[1:]) else 2.0
        if _devam_mi(o.no, y.no):
            return 0.0
        if y.no > o.no:
            return 3.0 if y.tur == "tekli" else 1.2
        if y.no == o.no:
            return None
        if y.no == (1,) and baslik_ardinda(y):
            return 0.5  # yeni bölümde numaralar baştan başlıyor
        if y.tur == "tekli":
            return 4.0 if y.no == (1,) and alti_var else None
        return 4.0 if y.no[0] == 1 else 5.0

    puan: List[float] = []
    geri: List[int] = []
    en_iyi = -1
    for n, y in enumerate(adaylar):
        agirlik = {"madde": 1.2, "coklu": 1.0, "tekli": 0.7}[y.tur]
        if y.kalan[:1].islower():  # "3.2.3 uyarınca ...": satıra bölünmüş atıf olabilir
            agirlik *= 0.35
        elif y.harf and re.match(r"\d+\.\d", y.kalan):  # sürüm notları tablosu: "A1.2.4 1.0 Updated wording"
            agirlik *= 0.1
        sonraki = adaylar[n + 1] if n + 1 < len(adaylar) else None
        alti_var = sonraki is not None and sonraki.anahtar[:-1] == y.anahtar
        dogal = y.no[0] <= 3 and all(p == 1 for p in y.no[1:])
        ust, kaynak = -(0.0 if dogal else 3.0 if y.tur == "tekli" else 1.2), -1
        aralik = range(max(0, n - SIRA_PENCERE), n)
        for k in ([en_iyi] if 0 <= en_iyi < aralik.start else []) + list(aralik):
            if puan[k] > ust and (b := bedel(adaylar[k], y, alti_var)) is not None and puan[k] - b > ust:
                ust, kaynak = puan[k] - b, k
        puan.append(ust + agirlik)
        geri.append(kaynak)
        if en_iyi < 0 or puan[n] > puan[en_iyi]:
            en_iyi = n
    secilen: Dict[int, _Aday] = {}
    n = en_iyi if puan[en_iyi] > 0 else -1
    while n >= 0:
        secilen[adaylar[n].satir] = adaylar[n]
        n = geri[n]
    return secilen, atla


def maddelere_ayir(satirlar: List[Satir]) -> List[Dict[str, Any]]:
    """
    Madde listesi döndürür: {id, no, bolum, baslik, metin, sayfa}. `baslik`, üst başlıkların yoludur
    ("Teknik özellikler › Güç kaynağı"); alt madde tek başına okunduğunda da anlaşılır.
    """
    if satirlar and all(s.no for s in satirlar):
        return _kodlu_maddeler(satirlar)
    secilen, icindekiler = _sirali_numaralar(satirlar)
    maddeler: List[Dict[str, Any]] = []
    giris: Dict[str, Any] = {"no": "", "bolum": "", "baslik": "Giriş", "metin": "", "sayfa": satirlar[0].sayfa if satirlar else None}
    acik = giris
    onceki: Optional[_Aday] = None
    basliklar: Dict[Tuple[Any, ...], str] = {}
    basliktan: Dict[int, Tuple[str, str]] = {}  # başlık sayılan kayıt: (kendi metni, üst başlık yolu)
    bolum = ""
    bekleyen: Optional[Satir] = None  # bölüm başlığı olabilecek, tamamı büyük harfli satır

    def ekle(s: Satir) -> None:
        if not acik["metin"]:
            acik["metin"] = s.metin
        elif s.paragraf or _BENT.match(s.metin):
            acik["metin"] += "\n" + s.metin
        elif acik["metin"].endswith("-") and s.metin[:1].islower():
            acik["metin"] = acik["metin"][:-1] + s.metin
        else:
            acik["metin"] += " " + s.metin

    for i, s in enumerate(satirlar):
        if i in icindekiler:
            continue
        if a := secilen.get(i):
            no, kalan = a.anahtar, a.kalan
            if onceki is not None and (onceki.harf != a.harf or a.no <= onceki.no):
                basliklar.clear()  # numaralar baştan başlıyor
            if bekleyen is not None:
                bolum, bekleyen = bekleyen.metin, None
            sonraki = secilen.get(i + 1)
            sonraki_yeni = sonraki is not None and sonraki.harf == a.harf and _devam_mi(a.no, sonraki.no)
            baslik = _baslik_mi(kalan, a.tur == "madde", sonraki_yeni)
            onceki = a
            basliklar = {k: v for k, v in basliklar.items() if k == no[: len(k)] and len(k) < len(no)}
            if baslik or kalan.endswith(":"):
                basliklar[no] = kalan.rstrip(":")[:160]
            yol = [v for k, v in sorted(basliklar.items()) if baslik or k != no]
            acik = {"no": a.yazi, "bolum": bolum, "baslik": " › ".join(yol), "metin": "" if baslik else kalan, "sayfa": s.sayfa}
            maddeler.append(acik)
            if baslik:
                basliktan[len(maddeler) - 1] = (kalan, " › ".join(v for k, v in sorted(basliklar.items()) if k != no))
            continue
        if bekleyen is not None:
            ekle(bekleyen)
            bekleyen = None
        if _bolum_basligi_mi(s.metin):
            bekleyen = s
        else:
            ekle(s)
    if bekleyen is not None:
        ekle(bekleyen)

    if not maddeler:
        return _parcala(satirlar)
    # Başlık sanılan ama altında ne metin ne alt madde olan kısa kayıt maddenin kendisidir ("9.1. IEC 60204-1")
    for i, (kendi, ust) in basliktan.items():
        alt_var = i + 1 < len(maddeler) and maddeler[i + 1]["no"].startswith(maddeler[i]["no"] + ".")
        if not maddeler[i]["metin"] and not alt_var:
            maddeler[i].update(metin=kendi, baslik=ust)
    # Metni olmayan kayıtlar yalnızca başlıktır; adları alt maddelerin yolunda durur
    sonuc = ([giris] if len(giris["metin"]) > 40 else []) + [m for m in maddeler if m["metin"]]
    return [{"id": f"m{i}", **m} for i, m in enumerate(sonuc, start=1)]


UZUN_MADDE = 12_000


def ayrim_uyarisi(maddeler: List[Dict[str, Any]]) -> str:
    """Maddeler büyük olasılıkla yanlış ayrıldıysa kullanıcıya gösterilecek uyarı; yoksa boş."""
    if not maddeler:
        return ""
    if len(maddeler) > 1 and not any(m["no"] for m in maddeler):
        return "Belgede madde numarası bulunamadı; metin eşit parçalara bölündü. Sonuçları belgenin aslıyla karşılaştırın."
    uzun = [m for m in maddeler if len(m["metin"]) > UZUN_MADDE]
    if uzun:
        yer = ", ".join(m["no"] or m["baslik"] for m in uzun[:3])
        return f"Bazı maddeler doğru ayrılmamış olabilir: çok uzun ({yer}). Numarasız bir ek ya da tanınmayan bir numara biçimi olabilir; bu maddeleri belgenin aslıyla karşılaştırın."
    return ""


def _parcala(satirlar: List[Satir]) -> List[Dict[str, Any]]:
    """Numaralı madde yoksa metni yaklaşık eşit parçalara böler."""
    parcalar: List[Dict[str, Any]] = []
    for s in satirlar:
        if not parcalar or len(parcalar[-1]["metin"]) + len(s.metin) > PARCA_KARAKTER:
            parcalar.append({"id": f"m{len(parcalar) + 1}", "no": "", "bolum": "", "baslik": f"Bölüm {len(parcalar) + 1}",
                             "metin": s.metin, "sayfa": s.sayfa})
        else:
            parcalar[-1]["metin"] += ("\n" if s.paragraf else " ") + s.metin
    return parcalar


# ---------------------------------------------------------------------------
# Belge türü
# ---------------------------------------------------------------------------
TURLER = {"teknik": "Teknik şartname", "idari": "İdari şartname", "sozlesme": "Sözleşme / özel şartname"}
_TUR_IPUCLARI = {
    "teknik": ("teknik şartname", "teknik özellik", "teknik sartname"),
    "idari": ("idari şartname", "ihaleye katıl", "geçici teminat", "isteklilerin", "idari sartname"),
    "sozlesme": ("sözleşme tasarısı", "özel şartname", "sözleşmenin konusu", "sözleşmenin tarafları", "gecikme cezası",
                 "sozlesme", "ozel sartname"),
}


def tur_tahmin(dosya_adi: str, satirlar: List[Satir]) -> str:
    ad = re.sub(r"[_\-]+", " ", dosya_adi.replace("İ", "i").replace("I", "ı").lower())
    bas = " ".join(s.metin for s in satirlar[:15]).replace("İ", "i").replace("I", "ı").lower()
    govde = " ".join(s.metin for s in satirlar).replace("İ", "i").replace("I", "ı").lower()
    puan = {t: sum(20 * (k in ad) + 10 * (k in bas) + min(govde.count(k), 5) for k in ipuclari)
            for t, ipuclari in _TUR_IPUCLARI.items()}
    en_iyi = max(puan, key=lambda t: puan[t])
    return en_iyi if puan[en_iyi] else "teknik"
