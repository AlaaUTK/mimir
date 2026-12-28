"""
Belge eklerini (EK-1, EK-2 … formlar, cetveller, tablolar) okur ve kütüphaneye ayrı birimler olarak verir.

Ekler son maddeden sonra gelen "EK-1" / "EKLER" başlığıyla başlar. Tablolar satır satır, hücreler " | " ile
ayrılarak yazılır; böylece hangi değerin hangi başlığa ait olduğu metinden okunabilir.
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Callable, Dict, List, Optional, Sequence, Tuple

import pymupdf

from src.ingestion.document_parser import MADDE_REGEX, PAGE_NUM_REGEX, PUA_ICONS_REGEX, FikraItem, MaddeItem, _tr_lower, read_raw_document

_EK_BASLIGI = re.compile(
    r"^(?:EK|Ek)\s*[-–:.]?\s*(?P<no>\d{1,2}|[IVX]{1,4})(?![\w./]*\d)(?=$|[\s\-–:.])(?!\s*(?:MADDE|Madde))(?P<ad>.*)$"
)
_EKLER = re.compile(r"^(?:EKLER|Ekler|EK|Ek)\s*:?$|^EK\s*:\s*[A-ZÇĞİÖŞÜ]")
# Metin içi anış ("Ek-1'de yer alan …") ve açıklama cümlesi başlık değildir
_ANIS = re.compile(r"^\s*(?:['’]|(?:sayılı\s+)?(?:cetvel|liste|tablo)\w*de\b|(?:de|da|deki|daki|inci|nci|üncü|ncı|ve|ile)\b)")
# Belgenin kabul ve değişiklik tarihlerini gösteren tablo
_ONAY = re.compile(
    r"^(?:\w+(?:nin|nın|nun|nün|de|da)\s+)?(?:Kabul\s+Edildiği|Yürürlüğe\s+Konulduğu|Değişiklik?\s+Yapıldığı|Değiştirildiği|Değişiklik\s+Yapan)\b"
    r"(?=.*(?:Toplant|Karar)|\s*$)"
)
_ROMEN = {"I": "1", "II": "2", "III": "3", "IV": "4", "V": "5", "VI": "6", "VII": "7", "VIII": "8", "IX": "9", "X": "10"}
_ONAY_SOZCUKLERI = set(
    "tarih tarihi sayı sayısı toplantı toplantısı toplantısının senato mütevelli heyet heyeti heyetin kabul edildiği yürürlüğe "
    "konulduğu değişiklik yapıldığı yapan değiştirildiği yönergenin yönergede yönetmeliğin usul ve esasların kararı karar".split()
)
PARCA_EN_COK = 4000
EK_EN_AZ = 60


def _baslik(satir: str) -> Optional[Tuple[str, str]]:
    """Ek başlığıysa (ek no, ad); numarasız ek için no boştur."""
    m = _EK_BASLIGI.match(satir)
    if m and not _ANIS.match(m.group("ad")) and len(satir) <= 160:
        return _ROMEN.get(m.group("no"), m.group("no")), m.group("ad").strip(" -–:.")
    if _EKLER.match(satir):
        return "", re.sub(r"^(?:EKLER|Ekler|EK|Ek)\s*:?\s*", "", satir)
    return None


def _onay_satiri(satir: str) -> bool:
    return bool(_ONAY.match(satir)) or all(k in _ONAY_SOZCUKLERI or k.isdigit() for k in re.findall(r"\w+", satir.lower().replace("i̇", "i")))


def _onayi_gec(satirlar: List[str], bas: int) -> int:
    while bas < len(satirlar) and _onay_satiri(satirlar[bas]):
        bas += 1
    return bas


def govdeyi_ayir(satirlar: List[str]) -> Tuple[List[str], List[str], bool]:
    """
    (madde metni, onay tablosu, ek var mı). Madde metni onay tablosunda ya da yürürlük / yürütme maddesinin hemen
    ardından gelen ek başlığında biter; ek içindeki örnek taslakların "MADDE 1" satırları belgenin maddesi sayılmaz.
    """
    for i in range(len(satirlar) // 12, len(satirlar)):
        if _ONAY.match(satirlar[i]):
            son = _onayi_gec(satirlar, i)
            ek_harf = sum(map(len, satirlar[son:]))
            return satirlar[:i], satirlar[i:son], ek_harf >= EK_EN_AZ
        if _baslik(satirlar[i]) and any(re.search(r"yürütür|yürütülür|yürürlüğe", s) for s in satirlar[max(0, i - 8): i]):
            return satirlar[:i], [], sum(map(len, satirlar[i:])) >= EK_EN_AZ
    return satirlar, [], False


def _sayfa_satirlari(page: "pymupdf.Page") -> List[str]:
    """Sayfanın satırları yukarıdan aşağıya; çizgili tablolar hücreleri ayrılmış satırlar hâlinde."""
    ogeler: List[Tuple[float, float, str]] = []
    kutular = []
    for tablo in page.find_tables().tables:
        satirlar = [
            [re.sub(r"\s+", " ", page.get_text("text", clip=h)).strip() if h else "" for h in r.cells] for r in tablo.rows
        ]
        dolu = [r for r in satirlar if any(r)]
        if len(dolu) < 2 or max(sum(bool(h) for h in r) for r in dolu) < 2:
            continue  # çerçeve, tablo değil
        kutular.append(pymupdf.Rect(tablo.bbox))
        for n, r in enumerate(dolu):
            ogeler.append((tablo.bbox[1] + n * 0.01, 0.0, " | ".join(h for h in r if h)))
    for blok in page.get_text("dict").get("blocks", []):
        for satir in blok.get("lines", []):
            kutu = pymupdf.Rect(satir["bbox"])
            orta = pymupdf.Point((kutu.x0 + kutu.x1) / 2, (kutu.y0 + kutu.y1) / 2)
            metin = "".join(s.get("text", "") for s in satir.get("spans", []))
            if metin.strip() and not any(orta in k for k in kutular):
                ogeler.append((kutu.y0, kutu.x0, metin))
    ogeler.sort(key=lambda o: o[0])
    out: List[str] = []
    sira: List[Tuple[float, float, str]] = []
    for oge in [*ogeler, None]:
        if oge is None or (sira and oge[0] - sira[0][0] > 3) or (sira and (oge[1] == 0.0 or sira[-1][1] == 0.0)):
            if sira:
                out.append(" ".join(p[2].strip() for p in sorted(sira, key=lambda o: o[1])))
            sira = []
        if oge is not None:
            sira.append(oge)
    return out


def _ad_sec(satirlar: List[str], kurum_adlari: Sequence[str]) -> str:
    """Başlığında ad yazmayan ekin adı: antet ("T.C.", kurum adı) dışındaki ilk satır."""
    antet = {"t.c."} | {_tr_lower(k) for k in kurum_adlari}
    return next((s for s in satirlar if _tr_lower(s).strip() not in antet and len(re.findall(r"[^\W\d]", s)) > 3), satirlar[0])[:110]


def ekleri_oku(yol: Path, prefix: str, onar: Callable[[List[str]], List[str]], kurum_adlari: Sequence[str] = ()) -> List[MaddeItem]:
    """Belgenin ekleri: her ek ayrı birim, uzun ekler bölümlere ayrılır."""
    if yol.suffix.lower() == ".pdf":
        with pymupdf.open(yol) as doc:
            sayfalar = [onar([l for l in page.get_text().splitlines() if l.strip()]) for page in doc]
            duz = [(n, s) for n, sayfa in enumerate(sayfalar) for s in sayfa]
            govde, onay, var = govdeyi_ayir([s for _, s in duz])
            if not var:
                return []
            ilk_sayfa = duz[len(govde) + len(onay)][0]
            satirlar = [s for n in range(ilk_sayfa, len(doc)) for s in onar(_sayfa_satirlari(doc[n]))]
            onay_bas = next((i for i, s in enumerate(satirlar) if _ONAY.match(s)), None) if onay else None
            if onay_bas is not None:
                satirlar = satirlar[_onayi_gec(satirlar, onay_bas):]
            elif not onay:
                satirlar = satirlar[next((i for i, s in enumerate(satirlar) if _baslik(s)), 0):]
    else:
        tum = onar(read_raw_document(yol, font_filter=False))
        govde, onay, var = govdeyi_ayir(tum)
        if not var:
            return []
        satirlar = tum[len(govde) + len(onay):]

    ekler: Dict[str, Tuple[str, List[str]]] = {}
    acik: Optional[str] = None
    for s in satirlar:
        s = unicodedata.normalize("NFC", PUA_ICONS_REGEX.sub("", s)).strip()
        if not s or PAGE_NUM_REGEX.match(s):
            continue
        b = _baslik(s)
        if not b and acik is None:  # onay tablosundan sonra başlıksız gelen form ya da tablo
            acik = ""
            ekler[acik] = ("", [s])
        # Ek formunun kendi "Ekler:" listesi yeni ek açmaz
        elif b and (b[0] or acik is None):
            acik, ad = b
            onceki_ad, govde_satirlari = ekler.get(acik, ("", []))
            ekler[acik] = (onceki_ad or ad, govde_satirlari)
        elif acik is not None:
            ekler[acik][1].append(s)

    maddeler: List[MaddeItem] = []
    for no, (ad, govde_satirlari) in ekler.items():
        if not govde_satirlari and not ad:
            continue
        if not no and len(ekler) > 1 and sum(map(len, govde_satirlari)) < 200:
            continue  # "EKLER" başlığı altındaki içindekiler listesi
        if (not ad or re.fullmatch(r"SAYILI\s+\w+", ad)) and govde_satirlari:
            ad = _ad_sec(govde_satirlari, kurum_adlari)
        parcalar: List[List[str]] = [[]]
        for s in govde_satirlari or [ad]:
            if parcalar[-1] and sum(len(p) + 1 for p in parcalar[-1]) + len(s) > PARCA_EN_COK:
                parcalar.append([])
            parcalar[-1].append(s)
        for n, p in enumerate(parcalar, start=1):
            bolum = f" ({n}. bölüm)" if n > 1 else ""
            maddeler.append(MaddeItem(
                madde_id=f"madde:{prefix}_ek{no}" + (f"b{n}" if n > 1 else ""), bolum="EKLER",
                madde_no=(f"Ek-{no}" if no else "Ek") + bolum, madde_basligi=ad,
                fikralar=[FikraItem(fikra_no=0, metin="\n".join(p))],
            ))
    return maddeler
