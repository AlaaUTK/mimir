"""
4'lük ↔ 100'lük not dönüşümünün kesin hesabı (src/utils/grade_conversion.py).

LLM'ler tablo değerlerini tahmin etmede güvenilir değildir. Bu modül metinde geçen 4'lük notları ve
"100 üzerinden 70" gibi sınırları yakalar, kütüphanedeki resmî dönüşüm tablolarından kesin karşılıklarını
hesaplar; sohbet ajanı ile Kırmızı Duvar denetçisinin prompt'una eklenecek bir "NOT DÖNÜŞÜMÜ" bloğu
üretir ve yazılan taslaktaki 100'lük/4'lük not çiftlerini tabloya göre düzeltir. Tablolar ve hangi tablonun uygulanacağını söyleyen kural kütüphane verisidir.
"""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

# 4'lük not: 0,50–4,00 arası, en az bir ondalık ("2,5", "2.50", "3,00/4"); yanında not bağlamı olmalı
_GPA_RE = re.compile(r"(?<![\d.,/])([0-4][.,]\d{1,2})(?![\d.,]*\s*/\s*100)(?![\d])")
_GPA_CONTEXT_RE = re.compile(r"ortalama|gno|agno|not|/\s*4|4['’]?\s*l[üu]k|dörtlü|4\s*üzerinden", re.I)
# 100'lük sınır: "100 üzerinden 70", "70/100", "en az 76.66/100"
_T100_RES = (
    re.compile(r"100\s*['’]?\s*(?:üzerinden|lük sistemde|lük sistemdeki)\s*(?:en\s*az\s*)?(\d{2,3}(?:[.,]\d{1,2})?)", re.I),
    re.compile(r"(\d{2,3}(?:[.,]\d{1,2})?)\s*/\s*100\b"),
)


def load_tables(path: Path) -> Dict[str, Any]:
    """
    Kütüphanenin not_tablolari.json dosyası: {"tablolar": {anahtar: tablo}, "kural": {madde_id, aciklama}}.
    Kütüphanede tablo yoksa boş sözlük döner.
    """
    if not Path(path).exists():
        return {}
    raw = json.loads(Path(path).read_text(encoding="utf-8"))
    for t in raw["tablolar"].values():
        t["_values"] = {round(float(k), 2): float(v) for k, v in t["degerler"].items()}
    return raw


def _fmt(x: float) -> str:
    return f"{x:.2f}".replace(".", ",")


def to_100(gpa: float, key: str, tables: Dict[str, Any]) -> Optional[float]:
    t = (tables.get("tablolar") or {}).get(key)
    return t["_values"].get(round(gpa, 2)) if t else None


def min_gpa_for(threshold: float, key: str, tables: Dict[str, Any]) -> Optional[float]:
    """100'lük sınırı karşılayan en düşük 4'lük not."""
    t = (tables.get("tablolar") or {}).get(key)
    if not t:
        return None
    ok = [g for g, v in t["_values"].items() if v >= threshold - 1e-9]
    return min(ok) if ok else None


# Sorunun not dönüşümünü açıkça sorduğunu gösteren ifadeler ("100'lük karşılığı", "dönüşüm tablosu" ...)
_CONVERSION_ASK_RE = re.compile(r"100'?\s*(?:lük|luk|üzerinden)|yüzlük|dönüşüm|dönüştür|karşılı(?:ğı|k gel)", re.IGNORECASE)


def chunk_madde_id(gpa: float, key: str, tables: Dict[str, Any]) -> Optional[str]:
    t = (tables.get("tablolar") or {}).get(key)
    if not t:
        return None
    for a in t["araliklar"]:
        if a["min"] - 1e-9 <= gpa <= a["max"] + 1e-9:
            return a["madde_id"]
    return None


def extract_gpas(text: str) -> List[float]:
    out: List[float] = []
    for m in _GPA_RE.finditer(text or ""):
        val = float(m.group(1).replace(",", "."))
        if not 0.5 <= val <= 4.0:
            continue
        window = text[max(0, m.start() - 60): m.end() + 25]
        if _GPA_CONTEXT_RE.search(window) and val not in out:
            out.append(round(val, 2))
    return out


def extract_100_thresholds(text: str) -> List[float]:
    out: List[float] = []
    for rx in _T100_RES:
        for m in rx.finditer(text or ""):
            val = float(m.group(1).replace(",", "."))
            if 30 <= val <= 100 and val not in out:
                out.append(val)
    return out


def conversion_context(
    grade_tables: Dict[str, Any], query_texts: Iterable[str], source_texts: Iterable[str] = (), max_items: int = 4,
    only_if_relevant: bool = False,
) -> Tuple[Optional[str], List[str]]:
    """
    Sorgu/talimat metinlerinde 4'lük not geçiyorsa NOT DÖNÜŞÜMÜ bloğunu ve kaynak olarak
    eklenmesi gereken madde kimliklerini (tablo aralıkları + kuralın maddesi) döndürür.
    Not geçmiyorsa (None, []) döner.
    only_if_relevant=True (sohbet): soruda veya kaynaklarda 100'lük bir sınır yoksa ve soru dönüşümü
    açıkça sormuyorsa da (None, []) döner; aksi halde model ilgisiz tablo bilgisini cevaba katıyor.
    """
    tables = grade_tables.get("tablolar") or {}
    if not tables:
        return None, []
    q = " ".join(t for t in query_texts if t)
    gpas = extract_gpas(q)[:max_items]
    if not gpas:
        return None, []
    thresholds = (extract_100_thresholds(q) + extract_100_thresholds(" ".join(t for t in source_texts if t)))[:max_items]
    if only_if_relevant and not thresholds and not _CONVERSION_ASK_RE.search(q):
        return None, []

    keys = list(tables)
    lines = ["NOT DÖNÜŞÜMÜ (resmî tablolardan program tarafından kesin hesaplanmıştır; sayıları buradan al, kendin hesaplama):"]
    ids: List[str] = []
    for g in gpas:
        parts = []
        for k in keys:
            v = to_100(g, k, grade_tables)
            parts.append(f"{tables[k]['kisa_ad']}: {_fmt(v) + '/100' if v is not None else 'tabloda yok'}")
            cid = chunk_madde_id(g, k, grade_tables)
            if cid and cid not in ids:
                ids.append(cid)
        lines.append(f"- {_fmt(g)}/4 → " + " · ".join(parts))
    for th in thresholds:
        parts = []
        for k in keys:
            mg = min_gpa_for(th, k, grade_tables)
            parts.append(f"{tables[k]['kisa_ad']}'na göre en az {_fmt(mg)}/4" if mg is not None else f"{tables[k]['kisa_ad']}: karşılık yok")
        lines.append(f"- '100 üzerinden {_fmt(th).replace(',00', '')}' sınırı → " + " · ".join(parts))
        for g in gpas:
            verdicts = []
            for k in keys:
                v = to_100(g, k, grade_tables)
                if v is not None:
                    verdicts.append(f"{tables[k]['kisa_ad']}'na göre {'KARŞILIYOR' if v >= th else 'KARŞILAMIYOR'} ({_fmt(v)})")
            lines.append(f"  · {_fmt(g)}/4 bu sınırı " + "; ".join(verdicts))
    kural = grade_tables.get("kural") or {}
    if kural.get("aciklama"):
        lines.append(f"- Hangi tablo uygulanır: {kural['aciklama']}")
    for k in keys:
        bid = tables[k].get("bilgi_madde_id")
        if bid and bid not in ids:
            ids.append(bid)
    if kural.get("madde_id"):
        ids.append(kural["madde_id"])
    return "\n".join(lines), ids


# "100 üzerinden 70’in (… 4’lük sistemde en az 2,72)", "100 üzerinden en az 60 (4 üzerinden 2,29)"
_CIFT_RE = re.compile(
    r"(?P<bas>100\s*üzerinden\s+(?:en\s+az\s+)?)(?P<yuz>\d{2,3}(?:[.,]\d{1,2})?)(?P<ek>(?:['’]\w+)?\s*)"
    r"(?P<ara>\((?P<tablo>[^()]*?)4\s*(?:üzerinden|['’]?\s*l[üu]k(?:\s+sistemde)?)\s+(?:en\s+az\s+)?)(?P<dort>[0-4][.,]\d{1,2})",
    re.IGNORECASE,
)


def _sayi(metin: str) -> float:
    return round(float(metin.replace(",", ".")), 2)


def _sayilar(metin: str) -> set:
    return {round(float(x.replace(",", ".")), 2) for x in re.findall(r"(?<![\d.,])\d{1,3}(?:[.,]\d{1,2})?(?![\d])", metin or "")}


def not_ciftlerini_duzelt(metin: str, yururlukteki: str, talimat: str, grade_tables: Dict[str, Any]) -> str:
    """
    Taslakta aynı sınırın 100'lük ve 4'lük yazımı birbirini tutmuyorsa tablodaki kesin karşılığı yazar.
    Yürürlükteki metinde zaten bulunan çiftlere dokunulmaz. Talimatta yalnızca 4'lük değer verilmişse o esas
    alınır ve 100'lük değer düzeltilir; diğer durumlarda 100'lük sınır esastır. Parantezde tablo adı yazmıyorsa
    ve kütüphanede birden çok tablo varsa hangisinin uygulanacağı bilinemez, çift olduğu gibi kalır.
    """
    tablolar = (grade_tables or {}).get("tablolar") or {}
    if not tablolar or not metin:
        return metin
    mevcut = {(_sayi(m["yuz"]), _sayi(m["dort"])) for m in _CIFT_RE.finditer(yururlukteki or "")}
    istenen = _sayilar(talimat)

    def _duzelt(m: "re.Match[str]") -> str:
        yuz, dort = _sayi(m["yuz"]), _sayi(m["dort"])
        adla = [k for k, t in tablolar.items() if t["kisa_ad"].lower() in m["tablo"].lower()]
        anahtar = adla[0] if adla else next(iter(tablolar)) if len(tablolar) == 1 else None
        if anahtar is None or (yuz, dort) in mevcut:
            return m.group(0)
        dogru_dort, dogru_yuz = min_gpa_for(yuz, anahtar, grade_tables), to_100(dort, anahtar, grade_tables)
        if dogru_dort == dort or dogru_yuz == yuz:
            return m.group(0)
        if dort in istenen and yuz not in istenen and dogru_yuz is not None:
            return f"{m['bas']}{_fmt(dogru_yuz).replace(',00', '')}{m['ek']}{m['ara']}{m['dort']}"
        return f"{m['bas']}{m['yuz']}{m['ek']}{m['ara']}{_fmt(dogru_dort)}" if dogru_dort is not None else m.group(0)

    return _CIFT_RE.sub(_duzelt, metin)
