"""
Seçili kütüphanenin kimliği (src/library/profil.py): ajanlara verilen kurum bilgisi, belge listesi ve
kullanıcının andığı belgenin bulunması.

Kodda kurum adı, belge kodu ya da konu eşlemesi yoktur; hepsi kütüphanenin tanımından (ad, tanıtım yazısı,
belge adları, takma adlar) üretilir. `corpus` bir `DocumentContextLoader`'dır.
"""

from __future__ import annotations

import re
from typing import Any, Dict, Iterable, List, Optional, Tuple

from src.library.levels import SEVIYELER, UST_KURUM
from src.utils.text_excerpt import stems, tr_lower

TANITIM_SINIRI = 4000   # tanıtım yazısının azami uzunluğu (karakter)
LISTE_SINIRI = 60       # isteme girecek en fazla belge


def profil(corpus: Any) -> Dict[str, Any]:
    return getattr(corpus, "profil", None) or {}


# ----------------------------------------------------------------------
# Kurum bilgisi
# ----------------------------------------------------------------------
def kurum_blogu(corpus: Any) -> str:
    """Sistem isteminin sonuna eklenen kurum ve kütüphane bilgisi; kütüphane adı bilinmiyorsa boştur."""
    p = profil(corpus)
    if not p.get("ad"):
        return ""
    kisa = p.get("kisa_ad") or ""
    ad = p["ad"] + (f" ({kisa})" if kisa and kisa != p["ad"] else "")
    satirlar = [
        "", "", "ÇALIŞILAN KÜTÜPHANE:",
        f"Ad: {ad}",
        "Kullanıcı başka bir kurum adı yazmadıkça her soru ve talep bu kütüphanenin kurumuyla ilgilidir.",
    ]
    if p.get("tanitim"):
        satirlar += [
            "Kütüphaneyi hazırlayanın tanıtımı (arka plan bilgisidir: terimleri, birimleri ve kurumun yapısını doğru anlamak "
            "için kullan; mevzuat hükmü değildir, hüküm yalnızca maddelerden çıkarılır):",
            "<<<", str(p["tanitim"]).strip()[:TANITIM_SINIRI], ">>>",
        ]
    return "\n".join(satirlar)


def kurumla(istem: str, corpus: Any) -> str:
    """Genel sistem istemine seçili kütüphanenin bilgisini ekler."""
    return istem + kurum_blogu(corpus)


def _kurum_adlari(corpus: Any) -> List[str]:
    p = profil(corpus)
    adlar = {k for k in [p.get("ad"), p.get("kisa_ad"), *(p.get("kurum_adlari") or [])] if k}
    return sorted(adlar, key=len, reverse=True)


def kisalt(ad: str, corpus: Any) -> str:
    """Etiketlerde baştaki uzun kurum adını kısa adıyla değiştirir."""
    ad, p = (ad or "").strip(), profil(corpus)
    if p.get("ad") and p.get("kisa_ad") and tr_lower(ad).startswith(tr_lower(p["ad"]) + " "):
        return f"{p['kisa_ad']} {ad[len(p['ad']):].strip()}"
    return ad


def adsiz(metin: str, corpus: Any) -> str:
    """Kurum adını metinden çıkarır: adı her belgede geçtiği için ilgili cümleyi seçmeye yaramaz."""
    for k in _kurum_adlari(corpus):
        metin = re.sub(rf"(?<!\w){re.escape(k)}(?:['’]\w+)?(?!\w)", " ", metin or "", flags=re.I)
    return re.sub(r"\s+", " ", metin or "").strip()


# ----------------------------------------------------------------------
# Belge listesi
# ----------------------------------------------------------------------
def belge_listesi(corpus: Any, metin: str = "", oncelikli: Iterable[str] = (), kod: bool = True, sinir: int = LISTE_SINIRI) -> str:
    """
    Kütüphanedeki belgelerin istem için listesi. Belge çoksa `metin`le ortak sözcüğü olanlar ve `oncelikli`
    mevzuat kimlikleri öne alınır; liste kısaltıldığında bu açıkça yazılır.
    """
    index = getattr(corpus, "doc_index", None) or {}
    belgeler = list(index.items())
    toplam = len(belgeler)
    if toplam > sinir:
        aranan, once = stems(adsiz(metin, corpus)), set(oncelikli)
        belgeler.sort(key=lambda x: (x[0] not in once, -len(aranan & stems(x[1]["ad"])), x[1]["degistirilemez"], x[1]["norm_seviyesi"]))
        belgeler = belgeler[:sinir]
    satirlar = []
    for _mid, b in belgeler:
        ek = SEVIYELER.get(b["norm_seviyesi"], "") + (", değiştirilemez" if b["degistirilemez"] else "")
        satirlar.append(f"- {'`' + b['madde_prefix'] + '` : ' if kod else ''}{b['ad']} ({ek})")
    if toplam > len(belgeler):
        satirlar.append(f"(Kütüphanede {toplam} belge var; talebe en yakın {len(belgeler)} tanesi yazıldı.)")
    return "\n".join(satirlar)


# ----------------------------------------------------------------------
# Metinde anılan belge
# ----------------------------------------------------------------------
_TUR_RE = re.compile(r"(yönetmeli[kğ]|yönerge|kanun|esas|ilke|politika|rehber|karar|tablo)\w*$")
_BAGLAC = {"ve", "ile", "için", "ilişkin", "dair", "hakkında", "usul", "sayılı"}
# Belge adlarında çok geçen, tek başına belgeyi ayırt etmeyen sözcükler
_HAFIF = {"eğitim", "öğretim", "sınav", "uygulama", "program", "öğrenci", "üniversite", "genel"}
_EK = r"(?:l[ae]r)?(?:s?[ıiuü])?(?:n?[ıiuü]n|n?[ae]|n?d[ae]n?|t[ae]n?|y[ae]|[yn][ıiuü])?"


def _sozcukler(metin: str) -> List[str]:
    metin = tr_lower(metin)
    metin = re.sub(r"\b(yan|ana)\s+(dal)", r"\1\2", metin)
    metin = re.sub(r"\b(ön)\s+(lisans)", r"\1\2", metin)
    return re.findall(r"[a-zçğıöşüâîû0-9]+", metin)


def _ayni(metindeki: str, addaki: str) -> bool:
    """Aynı sözcük mü, yalnızca çekim eki mi farklı ("programı" ~ "programları", ama "lisans" ≠ "lisansüstü")?"""
    if metindeki == addaki:
        return True
    kisa, uzun = sorted((metindeki, addaki), key=len)
    ortak = len(kisa)
    while ortak and kisa[:ortak] != uzun[:ortak]:
        ortak -= 1
    return ortak >= 4 and re.fullmatch(_EK, kisa[ortak:]) is not None and re.fullmatch(_EK, uzun[ortak:]) is not None


def _tur(sozcuk: str) -> str:
    m = _TUR_RE.match(sozcuk)
    return m.group(1).replace("ğ", "k") if m else ""


def _hafif(sozcuk: str) -> bool:
    return sozcuk in _BAGLAC or any(_ayni(sozcuk, h) for h in _HAFIF)


def _dizin(corpus: Any) -> List[Dict[str, Any]]:
    hazir = getattr(corpus, "_anilma_dizini", None)
    if hazir is not None:
        return hazir
    dizin = []
    for b in (getattr(corpus, "doc_index", None) or {}).values():
        ad = _sozcukler(adsiz(b["ad"], corpus))
        tur = next((t for s in reversed(ad) if (t := _tur(s))), "")
        adlar = []
        for i, a in enumerate([b["ad"], b.get("kisa_ad") or "", *(b.get("takma_adlar") or [])]):
            s = [x for x in _sozcukler(adsiz(a, corpus)) if x not in _BAGLAC]
            govde = [x for x in s if not _tur(x) and x not in ("yön", "yönt", "uyg", "s")]
            if govde:
                # Takma adlar tür sözcüğü olmadan da belgeyi gösterir ("Farabi", "ÇAP yönergesi")
                adlar.append({"tam": s if i != 1 else [], "govde": govde, "takma": i > 1})
        no = re.match(r"^\W*(\d{3,5})\s+sayılı\b", tr_lower(b["ad"]))
        dizin.append({
            "prefix": b["madde_prefix"], "tur": tur, "adlar": adlar, "kilitli": b["degistirilemez"],
            "ust_kurum": b["norm_seviyesi"] == UST_KURUM, "no": no.group(1) if no and tur == "kanun" else "",
        })
    try:
        corpus._anilma_dizini = dizin
    except AttributeError:
        pass
    return dizin


def belge_bul(corpus: Any, metin: str) -> Optional[str]:
    """
    Metinde adı açıkça geçen belgenin madde öneki (`madde_prefix`). Birden çok belge anılıyorsa ilk geçen, aynı yerde
    başlayan adlardan uzun olanı seçilir. İki belgeye eşit uyan ad belirsizdir ve sonuç üretmez.
    """
    sozcuk = [s for s in _sozcukler(metin) if s not in _BAGLAC]
    bulunan: List[Tuple[int, int, int, str]] = []  # (başlangıç, -uzunluk, eksik sözcük, önek)
    for b in _dizin(corpus):
        # Yazılı ad ya da takma ad aynen geçiyor
        for a in b["adlar"]:
            tam = a["tam"]
            if not tam or (len(tam) < 2 and not a["takma"]):
                continue
            for i in range(len(sozcuk) - len(tam) + 1):
                if all((_tur(sozcuk[i + k]) == _tur(t) != "") or _ayni(sozcuk[i + k], t) for k, t in enumerate(tam)):
                    bulunan.append((i, -len(tam), 0, b["prefix"]))
                    break
        # Kanun numarası: "2547 sayılı Kanun"
        if b["no"]:
            for i, s in enumerate(sozcuk):
                if s == b["no"] and any(_tur(x) == "kanun" for x in sozcuk[i + 1:i + 4]):
                    bulunan.append((i, -2, 0, b["prefix"]))
                    break
        # Kısaltılmış ad + tür: "lisans yönetmeliği" → "Lisans Eğitim-Öğretim Yönetmeliği"
        for i, s in enumerate(sozcuk):
            if not b["tur"] or _tur(s) != b["tur"]:
                continue
            en_iyi = None
            for a in b["adlar"]:
                j, gecen, ayirt, kurum = i, set(), False, False
                while j > 0:
                    x = sozcuk[j - 1]
                    es = next((g for g in a["govde"] if _ayni(x, g)), None)
                    if es is None and x == "yök" and b["ust_kurum"]:
                        kurum = ayirt = True
                    elif es is None:
                        break
                    else:
                        gecen.add(es)
                        ayirt = ayirt or not _hafif(es)
                    j -= 1
                if j == i or not ayirt or not gecen:
                    continue
                eksik = sum(1 for g in set(a["govde"]) - gecen if not _hafif(g) and g != "yök")
                aday = (eksik + (1 if b["kilitli"] and not kurum else 0), j - i, j)
                yeterli = eksik <= 1 or (eksik == 2 and sum(1 for g in gecen if not _hafif(g)) >= 2)
                if yeterli and (en_iyi is None or aday < en_iyi):
                    en_iyi = aday
            if en_iyi:
                bulunan.append((en_iyi[2], en_iyi[1], en_iyi[0], b["prefix"]))
    if not bulunan:
        return None
    bulunan.sort()
    ilk = bulunan[0]
    if any(x[:3] == ilk[:3] and x[3] != ilk[3] for x in bulunan[1:]):
        return None
    return ilk[3]
