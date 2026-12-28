"""
Atıf kalıpları: bir metindeki madde, fıkra, bent ve alt bent anışlarını konumlarıyla bulur.

Burada yalnızca metin okunur; anışın hangi belgeye ait olduğunu `citation_extractor` çözer. Tanınan biçimler:
"44 üncü maddesinin ikinci fıkrasının (b) bendi", "14, 43 ve 46 ncı maddeler", "17 ila 21 inci madde",
"53/A maddesi", "13/b-4 maddesi", "Madde 7 2. fıkra", "m. 12/3", "yukarıdaki madde", "aynı maddenin üçüncü
fıkrası", "bu fıkranın (d) bendi", "birinci fıkra".
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Tuple

_SIRA = ["birinci", "ikinci", "üçüncü", "dördüncü", "beşinci", "altıncı", "yedinci", "sekizinci", "dokuzuncu", "onuncu"]
SIRA_SAYISI = {w: str(i) for i, w in enumerate(_SIRA, start=1)}
SIRA_SAYISI.update({f"on {w}": str(10 + i) for i, w in enumerate(_SIRA[:9], start=1)})
SIRA_SAYISI.update({f"on{w}": str(10 + i) for i, w in enumerate(_SIRA[:9], start=1)})

# Sıra eki ("üncü", "’inci", "."). Her metnin tek bir eşleşme yolu vardır; boş eşleşme iki yoldan mümkün
# olsaydı "1, 2, 3, …" gibi uzun numara listelerinde arama süresi üstel artardı.
_ORD = r"(?:\s*['’.](?:\s*’?(?!ek\b)[a-zçğıöşü]{1,5})?|\s*(?!(?:bu|ila|ilâ|ile|ve|veya)\b)[a-zçğıöşü]{1,5})?"
_AYRAC = r"(?:,|ve|ile|veya|ilâ|ila|[-–])"
_NUM = r"(?:(?:geçici|gegici|ek)\s+)?(?<!\d)\d{1,3}(?:\s*/\s*[A-ZÇĞİÖŞÜ](?![a-zçğıöşü]{2})(?:\s*[-/]\s*\d{1,2})?|\s*/\s*\d{1,2}(?!\d)(?:\s*[-/]\s*[a-zçğıöşü]\b)?)?"
_MADDE_EK = r"madde(?:si|sinin|sine|sinde|sinden|siyle|leri|lerinin|lerine|lerinde|lerinden|leriyle|ler|lerin|lere|lerde|nin|ye|yi|yle|de|den|deki|sindeki|lerindeki)?"
MADDE_SONDA = re.compile(rf"(?P<list>{_NUM}{_ORD}(?:\s*{_AYRAC}\s*{_NUM}{_ORD})*)\s+(?P<ek>{_MADDE_EK})\b", re.IGNORECASE)
# "Madde 10", "md. 7/3", "m. 12": ardından tire gelirse madde başlığının kendisidir
MADDE_BASTA = re.compile(
    rf"\b(?:(?:geçici|ek)\s+)?(?:madde(?:si|leri|ler)?|md\.|m\.)\s*(?P<list>{_NUM}(?:\s*(?:,|ve|ile|veya)\s*{_NUM})*)(?!\s*[-–—]\s*[A-ZÇĞİÖŞÜ(])(?![\d./])",
    re.IGNORECASE,
)
NUMARA = re.compile(r"((?:geçici|gegici|ek)\s+)?(\d{1,3})(?:\s*/\s*([A-Za-zÇĞİÖŞÜçğıöşü]\b|\d{1,2}))?(?:\s*[-/]\s*(\d{1,2}|[a-zçğıöşü])\b(?!\s*[a-zçğıöşü]{2,4}\s+madde))?", re.IGNORECASE)
# "32/2, 61/2 ve 91/4 üncü fıkralarındaki": madde / fıkra çiftleri
KESIR_FIKRA = re.compile(rf"(?P<list>\d{{1,3}}/\d{{1,2}}{_ORD}(?:\s*(?:,|ve|ile|veya)\s*\d{{1,3}}/\d{{1,2}}{_ORD})*)\s+fıkra\w*", re.IGNORECASE)
KOMSU_MADDE = re.compile(r"\b(?P<yon>yukarıdaki|bir\s+önceki|önceki|sonraki|izleyen)\s+madde(?!ler)\w*", re.IGNORECASE)
AYNI_MADDE = re.compile(r"\b(?:aynı|anılan|söz\s+konusu|mezkûr)\s+madde\w*", re.IGNORECASE)
BU_MADDE = re.compile(r"\b(?:bu|işbu)\s+madde(?:nin|sinin)?\b", re.IGNORECASE)

_SIRA_RE = r"(?:on\s?)?(?:" + "|".join(_SIRA) + r")"
# Sıra eki tek kalıptır: büyük/küçük harf ayrımsız aramada "inci" ile "ıncı" aynı metne iki yoldan uyardı
_FNO = rf"(?:{_SIRA_RE}\b|\(?\d{{1,2}}\)?(?:\s*(?:['’.]\s*)?[ıiuü]?nc[ıiuü]\b|\.)?)"
FIKRA = re.compile(rf"(?P<f>{_FNO}(?:\s*(?:,|ve|ile|veya|ilâ|ila)\s*{_FNO})*)\s*(?:numaralı\s+)?fıkra\w*", re.IGNORECASE)
# "4-b bendi" biçiminde fıkra numarası bentle birlikte yazılır
_BNO = r"(?:\(\s*[a-zçğıöşü]{1,2}\s*\)|\(\s*\d{1,2}\s*\)|(?<![\wçğıöşü])[a-zçğıöşü]{1,2}\s*\)|(?<![\wçğıöşü’'])[a-zçğıöşü](?![\wçğıöşü]))"
BENT = re.compile(rf"(?:(?P<fb>\d{{1,2}})\s*[-/.]\s*)?(?P<b>{_BNO}(?:\s*(?:,|ve|ile|veya|ilâ|ila)\s*{_BNO})*)\s*(?:numaralı\s+)?(?:bend|bent|fıkra)\w*", re.IGNORECASE)
ALT_BENT = re.compile(r"\(?\s*(?P<a>\d{1,2}|[ivx]+|[a-z])\s*\)?\s*(?:numaralı\s+)?alt\s+(?:bend|bent)\w*", re.IGNORECASE)
_ARA = re.compile(r"(?:\s|,|['’]\w{1,4}\b|\bnin\b|\bnın\b)*")
_HARF = "abcçdefgğhıijklmnoöprsştuüvyz"


@dataclass
class Parca:
    """Madde içindeki yer: fıkra, bent, alt bent. Belirtilmeyenler boştur."""

    fikra: str = ""
    bent: str = ""
    alt_bent: str = ""


@dataclass
class MaddeAnisi:
    start: int
    end: int
    # (tür, numara, harf, parça): tür "" | "geçici" | "ek"
    maddeler: List[Tuple[str, str, str, Parca]] = field(default_factory=list)
    parcalar: List[Parca] = field(default_factory=list)  # madde adından sonra gelen fıkra / bent
    bicim: str = "numara"  # numara | basta | komsu | ayni | bu
    yon: int = 0
    ek: str = ""


def _dizi(text: str, kalip: str) -> List[str]:
    """"(a), (b) ve (d)" → a, b, d; "birinci ila üçüncü" → 1, 2, 3."""
    out: List[str] = []
    aralik = False
    for m in re.finditer(rf"ilâ|ila|{kalip}", text, re.IGNORECASE):
        w = m.group(0).lower().replace("i̇", "i")
        if w in ("ila", "ilâ"):
            aralik = True
            continue
        w = SIRA_SAYISI.get(re.sub(r"\s+", " ", w), re.sub(r"[^\wçğıöşü]", "", w))
        if aralik and out:
            a, b = out[-1], w
            if a.isdigit() and b.isdigit() and 0 < int(b) - int(a) < 30:
                out.extend(str(i) for i in range(int(a) + 1, int(b)))
            elif a in _HARF and b in _HARF and _HARF.index(a) < _HARF.index(b):
                out.extend(_HARF[_HARF.index(a) + 1: _HARF.index(b)])
        aralik = False
        out.append(w)
    return list(dict.fromkeys(out))


def _parca_oku(text: str, pos: int) -> Tuple[List[Parca], int]:
    """`pos` konumundan başlayan "ikinci fıkrasının (b) bendinin (1) numaralı alt bendi" dizisini okur."""
    def _atla(p: int) -> int:
        return _ARA.match(text, p).end()  # type: ignore[union-attr]

    son = pos
    fikralar: List[str] = []
    bentler: List[str] = []
    alt = ""
    p = _atla(pos)
    m = FIKRA.match(text, p)
    if m:
        fikralar = _dizi(m.group("f"), rf"{_SIRA_RE}\b|\d{{1,2}}")
        son, p = m.end(), _atla(m.end())
    m = BENT.match(text, p)
    if m:
        if m.group("fb") and not fikralar:
            fikralar = [m.group("fb")]
        bentler = _dizi(m.group("b"), r"\d{1,2}|(?<![\wçğıöşü])(?!ve\b|ile\b)[a-zçğıöşü]{1,2}(?![\wçğıöşü])")
        son, p = m.end(), _atla(m.end())
    m = ALT_BENT.match(text, p)
    if m:
        alt, son = m.group("a").lower(), m.end()
    if not (fikralar or bentler or alt):
        return [], pos
    if len(fikralar) > 1 and bentler:  # bent yalnızca son fıkraya aittir
        return [Parca(f) for f in fikralar[:-1]] + [Parca(fikralar[-1], b, alt) for b in bentler], son
    return [Parca(f, b, alt) for f in (fikralar or [""]) for b in (bentler or [""])], son


def _numaralar(liste: str) -> List[Tuple[str, str, str, Parca]]:
    out: List[Tuple[str, str, str, Parca]] = []
    onceki_son = 0
    for m in NUMARA.finditer(liste):
        tur = re.sub(r"\s+", "", (m.group(1) or "").lower()).replace("gegici", "geçici")
        no, ek, ek2 = m.group(2), m.group(3) or "", m.group(4) or ""
        ara = liste[onceki_son: m.start()]
        if out and re.search(r"ilâ|ila|[-–]", ara) and not out[-1][2]:
            a, b = int(out[-1][1]), int(no)
            if 0 < b - a <= 60:
                out.extend((out[-1][0], str(i), "", Parca()) for i in range(a + 1, b))
        onceki_son = m.end()
        if ek.isdigit():
            out.append((tur, no, "", Parca(fikra=ek, bent=ek2 if not ek2.isdigit() else "")))
        else:
            out.append((tur, no, ek, Parca(alt_bent=ek2) if ek2.isdigit() else Parca()))
    return out


def madde_anislari(text: str) -> List[MaddeAnisi]:
    """Metindeki bütün madde anışları (konum sırasıyla, çakışmasız)."""
    ham: List[MaddeAnisi] = []
    for m in MADDE_SONDA.finditer(text):
        ham.append(MaddeAnisi(m.start(), m.end(), _numaralar(m.group("list")), ek=m.group("ek").lower()))
    for m in MADDE_BASTA.finditer(text):
        on = re.match(r"(geçici|ek)\s", m.group(0), re.IGNORECASE)
        nolar = _numaralar(m.group("list"))
        if on:
            nolar = [(on.group(1).lower(), no, h, p) if not t else (t, no, h, p) for t, no, h, p in nolar]
        ham.append(MaddeAnisi(m.start(), m.end(), nolar, bicim="basta"))
    for m in KESIR_FIKRA.finditer(text):
        ham.append(MaddeAnisi(m.start(), m.end(), _numaralar(m.group("list"))))
    for m in KOMSU_MADDE.finditer(text):
        yon = 1 if m.group("yon").lower() in ("sonraki", "izleyen") else -1
        ham.append(MaddeAnisi(m.start(), m.end(), bicim="komsu", yon=yon))
    for m in AYNI_MADDE.finditer(text):
        ham.append(MaddeAnisi(m.start(), m.end(), bicim="ayni"))
    for m in BU_MADDE.finditer(text):
        ham.append(MaddeAnisi(m.start(), m.end(), bicim="bu"))
    ham.sort(key=lambda r: (r.start, -(r.end - r.start)))
    out: List[MaddeAnisi] = []
    for r in ham:
        if out and r.start < out[-1].end:
            continue
        r.parcalar, r.end = _parca_oku(text, r.end)
        out.append(r)
    return out


def ic_anislar(text: str, dolu: List[Tuple[int, int]]) -> List[Tuple[int, str, Parca]]:
    """
    Madde adı verilmeden yapılan fıkra / bent anışları: (konum, "bu" | "onceki" | "", yer). `dolu`
    aralıklarındaki anışlar bir madde atfının parçasıdır, alınmaz.
    """
    out: List[Tuple[int, str, Parca]] = []
    bakilan = 0
    for m in re.finditer(rf"\b(?P<yer>bu|işbu|yukarıdaki|önceki|bir\s+önceki)\s+fıkra\w*|{FIKRA.pattern}|{BENT.pattern}", text, re.IGNORECASE):
        if m.start() < bakilan or any(a <= m.start() < b for a, b in dolu):
            continue
        yer = (m.group("yer") or "").lower()
        if yer:
            alt, bakilan = _parca_oku(text, m.end())
            tur = "bu" if yer in ("bu", "işbu") else "onceki"
            if tur == "onceki" or any(p.bent for p in alt):
                out.extend((m.start(), tur, Parca("", p.bent, p.alt_bent)) for p in (alt or [Parca()]))
            continue
        parcalar, bakilan = _parca_oku(text, m.start())
        out.extend((m.start(), "", p) for p in parcalar)
    return out

