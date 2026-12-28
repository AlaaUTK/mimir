"""
Belge tanıma: dosya adından ve ilk satırlardan ad, tür, norm seviyesi ve tarih önerisi; kimlik üretimi;
belgenin başka metinlerde anılma kalıpları. Öneriler kütüphane ekranında kullanıcı tarafından değiştirilebilir.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional

from src.library import levels

_TR_ASCII = str.maketrans("çğıöşüâîûÇĞİÖŞÜÂÎÛ", "cgiosuaiuCGIOSUAIU")
_KUCUK_BAGLAC = {"ve", "ile", "veya", "ya", "da", "de", "için"}

_TITLE_STOP = re.compile(
    r"^(?:\w+\s+BÖLÜM\b|(?:GEÇİCİ\s+|EK\s+)?MADDE\s*\d|Resm[îi]\s+Gazete|Kanun\s+Numarası|Kabul\s+Tarihi|"
    r"Yayımlandığı|\(?\d+\)|Amaç\b|AMAÇ\b|Dayanak\b|DAYANAK\b|İlk\s+Yayın|Sayı\s*:|Tarih\s*:)",
    re.IGNORECASE,
)
# Başlığın bittiği satır tür sözcüğüyle sona erer; ardından gelen karar notu, bölüm adı vb. başlık değildir
_BASLIK_SONU = re.compile(
    r"(?:yönetmeli[kğ]i?|yönergesi?|kanunu?|anayasası|esaslar[ıi]?|ilkeleri|politikası|rehberi|tablosu)\s*(?:\(\d+\))?\s*$", re.I
)
_TYPE_WORD = re.compile(r"yönetmeli|yönerge|kanun|anayasa|esas|ilke|politika|rehber|kararname|tablo|karar", re.I)


# Yönerge ve usul-esas belgelerinde üst kurumun (YÖK, bakanlık, Cumhurbaşkanlığı) izleri
_UST_KURUM_IZI = re.compile(r"yükseköğretim (?:kurul|kurumlar)|bakanlığı|cumhurbaşkan")


def tr_lower(text: str) -> str:
    return text.replace("I", "ı").replace("İ", "i").lower()


def tr_baslik(text: str) -> str:
    """'ÇİFT ANADAL YÖNERGESİ' -> 'Çift Anadal Yönergesi' (yalnızca tamamı büyük harfli adlar çevrilir)."""
    text = re.sub(r"\s+", " ", text).strip()
    harfler = [c for c in text if c.isalpha()]
    if not harfler or sum(c.isupper() for c in harfler) < 0.8 * len(harfler):
        return text

    def _kelime(m: "re.Match[str]") -> str:
        low = tr_lower(m.group(0))
        if low in _KUCUK_BAGLAC and m.start() > 0:
            return low
        ilk = {"i": "İ", "ı": "I"}.get(low[0], low[0].upper())
        return ilk + low[1:]

    return re.sub(r"[^\W\d_]+", _kelime, text)


def slug(text: str, azami: int = 48) -> str:
    out = re.sub(r"[^a-z0-9]+", "_", text.translate(_TR_ASCII).lower()).strip("_")
    if len(out) > azami:
        out = out[:azami].rsplit("_", 1)[0] if "_" in out[:azami] else out[:azami]
    return out.strip("_") or "belge"


def benzersiz(aday: str, kullanilan: Iterable[str]) -> str:
    dolu = set(kullanilan)
    out, n = aday, 2
    while out in dolu:
        out, n = f"{aday}_{n}", n + 1
    return out


def kanun_no(ad: str) -> Optional[str]:
    """'4857 sayılı İş Kanunu' / '4857 İş Kanunu' -> '4857' (kanun ya da KHK değilse None)."""
    if not re.search(r"kanun|khk", tr_lower(ad)) or re.search(r"yönetmeli|yönerge|esas|ilke", tr_lower(ad)):
        return None
    m = re.match(r"^\s*(\d{2,5})\b", ad) or re.search(r"\b(\d{2,5})\s*sayılı", ad, re.I)
    return m.group(1) if m else None


def _dosya_adi(dosya: str) -> str:
    ad = re.sub(r"\.(pdf|docx|txt)$", "", dosya, flags=re.I).replace("_", " ")
    sirasiz = re.sub(r"^(?:0\d+|\d{1,3})\s*[-.]?\s+", "", ad)  # dosyaların başındaki sıra numarası
    return re.sub(r"\s+", " ", ad if kanun_no(ad) and not ad.startswith("0") else sirasiz).strip()


def _metin_basligi(satirlar: List[str]) -> str:
    parcalar: List[str] = []
    for s in satirlar[:12]:
        s = s.strip()
        if not s or re.fullmatch(r"[\d\s/.-]+", s):
            continue
        if _TITLE_STOP.match(s):
            break
        if parcalar and _BASLIK_SONU.search(tr_lower(parcalar[-1])) and not _BASLIK_SONU.search(tr_lower(s)):
            break
        parcalar.append(s)
        if len(parcalar) >= 6:
            break
    ad = re.sub(r"\s+", " ", " ".join(parcalar)).strip()
    # Başlık satırları iki kez basılmışsa tek kopya kalsın
    yari = len(ad) // 2
    if len(ad) > 20 and ad[:yari].strip() == ad[yari:].strip():
        ad = ad[:yari].strip()
    return ad


def _tur(ad: str) -> str:
    low = tr_lower(ad)
    if "anayasa" in low and "yönetmeli" not in low:
        return "Anayasa"
    # Adın sonundaki tür sözcüğü belirleyicidir ("... Kanununun Uygulanmasına İlişkin Yönetmelik")
    adaylar = [
        ("yönetmeli", "Yönetmelik"), ("yönerge", "Yönerge"), ("politika", "Politika"), ("rehber", "Rehber"),
        ("aydınlatma", "Rehber"), ("esas", "Usul ve Esaslar"), ("ilke", "Usul ve Esaslar"), ("tablo", "Tablo"),
        ("karar", "Karar"), ("khk", "Kanun Hükmünde Kararname"), ("kararname", "Kanun Hükmünde Kararname"), ("kanun", "Kanun"),
    ]
    en_son = max(((low.rfind(k), tur) for k, tur in adaylar if k in low), default=None)
    if en_son is None:
        return "Diğer"
    if en_son[1] == "Usul ve Esaslar" and "yönetmeli" in low[max(low.rfind("esas"), low.rfind("ilke")):]:
        return "Yönetmelik"
    return en_son[1]


def kurum_belgesi_mi(ad: str, satirlar: List[str], kurum_adlari: Iterable[str]) -> bool:
    metin = tr_lower(" ".join([ad, *satirlar[:60]]))
    return any(tr_lower(k) in metin for k in kurum_adlari if k and len(k) >= 3)


def belge_oner(dosya: str, satirlar: List[str], kurum_adlari: Iterable[str]) -> Dict[str, Any]:
    """Yüklenen belge için ad, tür, seviye, kilit ve tarih önerir."""
    kurum_adlari = [k for k in kurum_adlari if k]
    dosya_adi = _dosya_adi(dosya)
    metin_adi = re.sub(r"\s*\(\d{1,2}\)$", "", _metin_basligi(satirlar))
    metin_adi = re.sub(r"^E?-?\d{6,}[-.\d]*\s+", "", metin_adi)  # evrak sayısı
    # Kurum adından önce gelen kısa parçalar (T.C., sayfa ve şekil numarası) başlığa ait değildir
    for k in kurum_adlari:
        yer = [m.start() for m in re.finditer(_harf_deseni(k), metin_adi, re.I)]
        if yer and yer[-1] <= 45 and not _TYPE_WORD.search(metin_adi[: yer[-1]]):
            metin_adi = metin_adi[yer[-1]:]
            break
    ad = metin_adi if _TYPE_WORD.search(metin_adi) and 10 <= len(metin_adi) <= 260 else dosya_adi
    ad = tr_baslik(ad)
    for k in kurum_adlari:
        ad = re.sub(rf"^{_harf_deseni(k)}", lambda m, k=k: k, ad, flags=re.I)
    bas = " ".join(satirlar[:15])
    m = re.search(r"Kanun\s+Numarası\s*:?\s*(\d{2,5})", bas)
    if m and not kanun_no(ad):
        ad = f"{m.group(1)} sayılı {re.sub(r'^\d+\s+', '', ad)}"
    if kanun_no(dosya_adi) and not kanun_no(ad):
        ad = re.sub(r"^(\d{2,5})\s+(?!sayılı)", r"\1 sayılı ", tr_baslik(dosya_adi))
    if kanun_no(ad):
        ad = re.sub(r"^(\d{2,5})\s+(?!sayılı)", r"\1 sayılı ", ad)
    tur = _tur(ad)
    # Adında bir üniversite geçen belge de kurum belgesi sayılır (kütüphanenin kurum adları eksik yazılmış olabilir)
    kurum = kurum_belgesi_mi(ad, satirlar, kurum_adlari) or bool(re.search(r"\w+ üniversitesi\b", tr_lower(ad)))
    if tur == "Anayasa":
        seviye = levels.ANAYASA
    elif tur in ("Kanun", "Kanun Hükmünde Kararname"):
        seviye = levels.KANUN
    elif tur in ("Politika", "Rehber"):
        seviye = levels.POLITIKA
    elif not kurum and (tur == "Yönetmelik" or _UST_KURUM_IZI.search(tr_lower(" ".join([ad, *satirlar[:25]])))):
        seviye = levels.UST_KURUM
    else:
        seviye = levels.KURUM_YONETMELIGI if tur == "Yönetmelik" else levels.YONERGE
    m = re.search(r"Resm[îi]\s+Gazete\s+Tarihi\s*:?\s*(\d{1,2})[./](\d{1,2})[./](\d{4})", bas)
    tarih = f"{m.group(3)}-{int(m.group(2)):02d}-{int(m.group(1)):02d}" if m else None
    return {
        "ad": ad,
        "kisa_ad": kisa_ad(ad, kurum_adlari),
        "norm_turu": tur,
        "norm_seviyesi": seviye,
        "degistirilemez": levels.varsayilan_kilit(seviye),
        "yururluk_tarihi": tarih,
    }


def kisa_ad(ad: str, kurum_adlari: Iterable[str] = ()) -> str:
    """Ekranda ve istemlerde kullanılan kısa ad: kurum adı atılır, uzun adlar kısaltılır."""
    out = ad
    for k in sorted((k for k in kurum_adlari if k), key=len, reverse=True):
        out = re.sub(rf"^\s*{_harf_deseni(k)}\s*[-–]?\s*", "", out, flags=re.I)
    # Kurum adları yazılmamış kütüphanede de baştaki "… Üniversitesi" kısaltmada yer kaplamasın
    out = re.sub(r"^(?:[\w.]+\s+){1,5}?[üÜ]n[iİ]vers[iİ]tes[iİ]\s+(?=\S+\s+\S)", "", out, flags=re.I)
    out = re.sub(r"^(\d{2,5}) sayılı\s+", r"\1 s. ", out).strip() or ad
    if len(out) > 70:
        out = out[:67].rsplit(" ", 1)[0] + "…"
    return out


# ----------------------------------------------------------------------
# Belgenin metinlerde anılma kalıpları
# ----------------------------------------------------------------------
_HARF = {"i": "[iİ]", "ı": "[ıI]"}
_TUR_SONU = re.compile(
    r"\s*(?:(?:hakkında|ilişkin|dair)\s+)?(yönetmeli|yönerge|kanun|usul\s*(?:ve)?\s*esas|esas|ilke|politika|rehber)\w*\s*$"
)


def _harf_deseni(text: str) -> str:
    # "Eğitim-Öğretim" ile "Eğitim ve Öğretim" aynı adın iki yazımıdır: "ve" isteğe bağlıdır
    kelimeler = [k for k in re.findall(r"\w+", tr_lower(text)) if k != "ve"]
    return r"[\s,'’()\-–./]+(?:ve\s+)?".join("".join(_HARF.get(c, re.escape(c)) for c in k) for k in kelimeler)


def anilma_desenleri(belge: Dict[str, Any], kurum_adlari: Iterable[str] = ()) -> List[str]:
    """
    Belge metinlerinde bu belgeye yapılan anışları bulan regex listesi. Belgede elle yazılmış
    `desenler` varsa yalnızca onlar kullanılır; yoksa ad, kısa ad ve `takma_adlar`dan üretilir.
    """
    if belge.get("desenler"):
        return list(belge["desenler"])
    adlar = [str(belge.get("ad") or ""), *[str(a) for a in belge.get("takma_adlar") or []]]
    out: List[str] = []
    no = kanun_no(adlar[0])
    if no:
        cap = r"[A-ZÇĞİÖŞÜ][\wçğıöşü]*"
        out.append(rf"(?<!\d){no}\s*[sS]ayılı(?:(?:\s+(?:ve|ile|veya))?\s+(?-i:{cap})){{0,12}}?\s+(?:Kanun|KHK)\w*")
        out.append(rf"(?<!\d){no}\s*sayılı")
    if belge.get("norm_seviyesi") == levels.ANAYASA:
        out.append(r"Anayasa(?!l|\w*\s+(?:Mahkeme|Hukuk|Yargı))\w*")
        return out
    for ad in adlar:
        low = re.sub(r"\([^)]*\)", " ", tr_lower(ad))
        for k in sorted((tr_lower(k) for k in kurum_adlari if k), key=len, reverse=True):
            low = low.replace(k, " ")
        low = re.sub(r"^\s*\d{2,5}\s*(?:sayılı|s\.)?\s+", "", re.sub(r"\s+", " ", low).strip())
        m = _TUR_SONU.search(low)
        govde, tur = (low[: m.start()], m.group(1)) if m else (low, "")
        if len(re.findall(r"\w{3,}", govde)) < (1 if no else 2) and not (tur and len(govde.strip()) >= 5):
            continue
        desen = _harf_deseni(govde)
        if not desen:
            continue
        if tur:
            tur_desen = r"[uU]sul(?:\s+ve)?\s+[eE]sas\w*" if tur.startswith("usul") else _harf_deseni(tur) + r"\w*"
            desen += rf"\w*[\s,]+(?:(?:[hH]akkında|[iİ]lişkin|[dD]air)\s+)?{tur_desen}"
        if desen not in out:
            out.append(desen)
    return out
