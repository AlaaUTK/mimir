"""
Atıf (citation) grafı çıkarıcısı.

Bir kütüphanenin işlenmiş belgelerinden maddeler arası hukuki atıfları **metnin kendisinden** çıkarır.

Aşamalar
--------
1. Belge adı tanıma: her fıkra/bent metninde kütüphanedeki belgelerin adları, "bu Yönerge" gibi öz
   anışlar ve kütüphane dışı mevzuat adları konumlarıyla bulunur. Adı birebir yazılmamış belgeler
   (sözcüğü eksik ya da farklı ekli) ad benzerliğiyle eşlenir.
2. Madde atfı tanıma: madde, fıkra, bent ve alt bent anışları (bkz. `atif_kaliplari`).
3. Çözümleme: her madde atfı, aynı cümlede kendisinden önce gelen en yakın belge adına bağlanır. Belge
   adı yoksa atıf belge içidir. Kenarın `yerler` listesi, atfın hangi fıkra/bentten hangi fıkra/bende
   yapıldığını tek tek tutar.
4. Hiçbir atıf sessizce atılmaz: kütüphane dışı mevzuat `dis_atiflar`, kütüphanede bulunmayan madde
   `cozumlenemeyen_atiflar`, madde numarasız belge atıfları `belge_atiflari`, maddenin kendi fıkra ve
   bentlerine yaptığı atıflar `ic_atiflar` listesindedir. Kanunlardaki değişiklik notları atıf sayılmaz.
5. Uzman eşlemeleri: metinde madde numarasıyla geçmeyen bağlar kütüphane tanımından eklenir. Bu
   kenarlarda `kaynak: "uzman_eslemesi"` yazar.

Atıf yapmadan aynı konuyu düzenleyen maddeler `iliski_kurucu` ile ayrıca `iliskiler` listesine yazılır.

İlişki tipleri: DAYANAK_ALIR, SURE_VEYA_SAYI_BAGLAR, ISTISNA_GETIRIR, USUL_BELIRLER, KAVRAM_TANIMLAR.
"""

from __future__ import annotations

import re
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import datetime
from typing import Any, Dict, Iterable, List, Literal, Optional, Tuple

from pydantic import BaseModel, Field

from src.ingestion.atif_kaliplari import MaddeAnisi, Parca, ic_anislar, madde_anislari
from src.library.levels import KANUN, KURUM_YONETMELIGI, YONERGE
from src.library.tanima import anilma_desenleri, kanun_no, tr_lower


RelationType = Literal[
    "DAYANAK_ALIR",
    "SURE_VEYA_SAYI_BAGLAR",
    "ISTISNA_GETIRIR",
    "USUL_BELIRLER",
    "KAVRAM_TANIMLAR",
]


class ResolvedGraphEdge(BaseModel):
    """Maddeden maddeye çözümlenmiş atıf kenarı (kaynak madde, hedef maddeye atıf yapar)."""

    kaynak_madde_id: str
    hedef_madde_id: str
    kaynak_mevzuat_id: str
    hedef_mevzuat_id: str
    iliski_tipi: RelationType
    atif_metni: str
    fikra_no: str
    kaynak: str = "metin_atfi"  # metin_atfi | uzman_eslemesi
    yerler: List[Dict[str, Any]] = Field(default_factory=list)  # atfın geçtiği ve gösterdiği fıkra / bentler
    yon: str = "belge_ici"  # belge_ici | ust_norma | ayni_seviye | alt_norma


# ============================================================================
# 1. BELGE ADI TANIMA
# ============================================================================

# Külliyat dışı mevzuat anışları: bunlardan sonra gelen madde numaraları kenar üretmez.
_CAP_WORD = r"[A-ZÇĞİÖŞÜ][\wçğıöşü]*"
_CAP_SEQ = rf"{_CAP_WORD}(?:\s+(?:ve|ile|veya|\(\d+\s*sayılı\s+KHK\))?\s*{_CAP_WORD}){{0,14}}"
EXTERNAL_LAW_PATTERNS: List[str] = [
    # "5510 sayılı Sosyal Sigortalar ve Genel Sağlık Sigortası Kanunu", "3713 sayılı Terörle Mücadele Kanunu"
    # (kütüphanede bulunan kanunların numaraları hariç; bkz. Taniyici)
    rf"(?<!\d)(?!(?:@ICERDEKI@)\b)\d{{1,5}}\s*(?:sayılı|Sayılı|SAYILI)(?:\s+{_CAP_SEQ})?",
    r"Cumhurbaşkanlığı\s+Kararname\w*",
    r"Anayasa\w*",
    r"KHK",
]

# "bu Yönetmelik", "işbu Yönerge" gibi belgenin kendisine yapılan anışlar
SELF_MENTION_REGEX = re.compile(
    r"\b(?:bu|işbu)\s+(?:Yönetmeli\w*|Yönerge\w*|Kanun\w*|Esas\w*|Usul\s+ve\s+Esas\w*|Karar\w*)",
    re.IGNORECASE,
)

# Tür adı (belge adı vermeden): "Kanunun 44 üncü maddesi", "Yönetmeliğin 10 uncu maddesi"
GENERIC_TYPE_REGEX = re.compile(
    r"\b(Kanun|Yönetmeli|Yönerge|Esaslar)\w*(?=\s*['’]?\w*\s+(?:\d|geçici|ek\b|madde\s+\d))",
    re.IGNORECASE,
)

# Adıyla anılan mevzuat ("... Uygulama Esasları Yönetmeliği", "Ceza Muhakemesi Kanunu"): tür sözcüğü bulunur,
# ad geriye doğru büyük harfli sözcükler ve bağlaçlarla genişletilir
_ILISKIN = r"(?:[İi]lişkin|[Hh]akkında|[Dd]air)"
_TUR_SOZCUGU = re.compile(
    rf"\b(?P<tur>{_ILISKIN}\s+(?:Yönetmeli[kğ]|Yönerge|Kanun|Tebliğ|(?:Usul\s+ve\s+)?Esaslar|İlkeler)"
    rf"|(?:Kanun(?:u|un)|Yönetmeliğ?i|Yönergesi|(?:Usul\s+ve\s+)?Esasları|İlkeleri|Tebliği)(?!\w*\s+(?:{_ILISKIN}\s+)?(?:Kanun|Yönetmeli|Yönerge)))\w*"
)
_AD_BAGLACI = {"ve", "ile", "veya", "ilişkin", "hakkında", "hakkındaki", "dair", "için", "arası", "tabi", "uygulanacak", "yapılacak"}
_AD_ONU = {"bu", "işbu", "aynı", "anılan", "ilgili", "söz", "sayılı", "madde", "adı", "mülga", "mezkûr"}


def adli_mevzuat(text: str, ad_sozlugu: Iterable[str] = ()) -> List[Tuple[int, int, str]]:
    """Metinde adıyla anılan mevzuatın (başlangıç, bitiş, tür) listesi. `ad_sozlugu`: küçük harfle yazılsa da ada ait sayılan sözcükler."""
    out: List[Tuple[int, int, str]] = []
    onceki_ad = 0  # ad, önündeki başka bir mevzuat adına taşmaz
    for m in _TUR_SOZCUGU.finditer(text):
        bas = m.start()
        kayma = max(onceki_ad, m.start() - 260)
        onceki_ad = m.end()
        sozcukler = list(re.finditer(r"[^\W\d_]+", text[kayma: m.start()]))
        onceki = m.start()
        for w in reversed(sozcukler):
            ara = text[kayma + w.end(): onceki]
            kucuk = tr_lower(w.group(0))
            if not re.fullmatch(r"\s*[-–,]?\s*", ara) or kucuk in _AD_ONU or ("," in ara and onceki == m.start()):
                break
            if w.group(0)[0].isupper():
                bas = kayma + w.start()
            elif kucuk not in _AD_BAGLACI and kucuk not in ad_sozlugu:
                break
            onceki = kayma + w.start()
        if bas < m.start():
            out.append((bas, m.end(), re.sub(rf"^{_ILISKIN}\s+", "", m.group("tur"))))
    return out


@dataclass
class Mention:
    start: int
    end: int
    kind: str  # doc | self | external | generic
    mevzuat_id: Optional[str] = None
    generic_type: Optional[str] = None
    ad: str = ""


class Taniyici:
    """
    Bir kütüphanedeki belgelerin metinlerde anılışını bulur. Kalıplar belge kaydındaki `desenler`den ya da
    belgenin adından gelir (src/library/tanima.py). Aynı adı taşıyan belgelerde (ör. YÖK'ün ve kurumun
    "Lisansüstü Eğitim ve Öğretim Yönetmeliği") hangisinin kastedildiğini çevredeki sözcükler ve kaynak
    belgenin seviyesi belirler.
    """

    def __init__(self, belgeler: List[Dict[str, Any]], kurum_adlari: Iterable[str] = ()) -> None:
        self.seviye = {f"mevzuat:{b['belge_id']}": int(b["norm_seviyesi"]) for b in belgeler}
        self.kanun_no = {f"mevzuat:{b['belge_id']}": no for b in belgeler if (no := kanun_no(b["ad"]))}
        # (belge, kalıp, metinde aranacak sabit parça): sabit parça geçmiyorsa kalıp hiç çalıştırılmaz
        self.kaliplar: List[Tuple[str, re.Pattern, str]] = []
        for b in belgeler:
            for desen in anilma_desenleri(b, kurum_adlari):
                no = self.kanun_no.get(f"mevzuat:{b['belge_id']}")
                sabit = "" if b.get("desenler") else no if no and no in desen else _sabit_parca(desen)
                self.kaliplar.append((f"mevzuat:{b['belge_id']}", re.compile(desen, re.IGNORECASE), sabit))
        icerdeki = "|".join(sorted(set(self.kanun_no.values()))) or "0000000"
        self.kurum_sozcukleri = {w for k in kurum_adlari for w in _ad_sozcukleri(k)}
        self.ad_sozlugu = {w for b in belgeler for w in re.findall(r"[a-zçğıöşü]{3,}", tr_lower(b["ad"]))} | {"dal", "ana", "yan"}
        self.ad_kumeleri = [
            (f"mevzuat:{b['belge_id']}", _tur_koku(b["ad"]), _ad_sozcukleri(b["ad"]) - self.kurum_sozcukleri) for b in belgeler
        ]
        self.dis_kaliplar = [re.compile(p.replace("@ICERDEKI@", icerdeki)) for p in EXTERNAL_LAW_PATTERNS]
        kurum = "|".join(re.escape(tr_lower(k)) for k in kurum_adlari if k)
        self.kurum_re = re.compile(rf"(?:{kurum}|üniversite(?:miz|si)?)\w*\W*$") if kurum else re.compile(r"üniversite(?:miz|si)?\w*\W*$")

    def _sec(self, adaylar: List[str], text: str, start: int, kaynak: str) -> str:
        """Aynı yerde birden çok belge eşleştiyse kastedileni seçer."""
        if len(adaylar) == 1:
            return adaylar[0]
        once_gelen = tr_lower(text[max(0, start - 70): start])
        kurumda = self.seviye.get(kaynak, KURUM_YONETMELIGI) >= KURUM_YONETMELIGI
        if re.search(r"(?:yükseköğretim kurulu\w*|yök)\W*$", once_gelen):
            alt = False
        elif self.kurum_re.search(once_gelen):
            alt = True
        else:
            alt = kurumda
        uygun = [a for a in adaylar if (self.seviye[a] >= KURUM_YONETMELIGI) == alt] or adaylar
        return next((a for a in uygun if a != kaynak), uygun[0]) if kaynak not in uygun else kaynak

    def bul(self, text: str, known_ids: set, kaynak: str) -> List[Mention]:
        """Metindeki belge anışlarını konumlarıyla döndürür (çakışmalarda en uzun eşleşme kazanır)."""
        low = tr_lower(text)
        bulunan: Dict[Tuple[int, int], List[str]] = {}
        for mev_id, pat, sabit in self.kaliplar:
            if mev_id not in known_ids or (sabit and sabit not in low):
                continue
            for m in pat.finditer(text):
                ids = bulunan.setdefault((m.start(), m.end()), [])
                if mev_id not in ids:
                    ids.append(mev_id)
        raw = [Mention(a, b, "doc", mevzuat_id=self._sec(ids, text, a, kaynak)) for (a, b), ids in bulunan.items()]
        for pat in self.dis_kaliplar:
            for m in pat.finditer(text):
                raw.append(Mention(m.start(), m.end(), "external", ad=m.group(0) if _mevzuat_mi(m, text) else ""))
        for bas, son, tur in adli_mevzuat(text, self.ad_sozlugu):
            if any(not (son <= r.start or bas >= r.end) for r in raw):
                continue
            # Cümlenin önceki sözcükleri ada yapışmış olabilir: ad, virgül ve bağlaçlardan sonra kısaltılarak da denenir
            baslar = [bas, *(bas + m.end() for m in re.finditer(r",\s*|\s(?:ile|ve)\s+", text[bas:son]))]
            secilen: Optional[Tuple[str, int]] = None
            for b in baslar:
                sozcukler = _ad_sozcukleri(re.sub(r"\w+$", tur, text[b:son])) - self.kurum_sozcukleri
                if sozcukler and (mev_id := self._benzer_ad(_tur_koku(tur), sozcukler, text, b, kaynak, known_ids)):
                    secilen = (mev_id, b)
                    break
            if secilen:
                raw.append(Mention(secilen[1], son, "doc", mevzuat_id=secilen[0], ad=text[secilen[1]:son]))
            elif not tur.startswith("İlke") and _ad_sozcukleri(re.sub(r"\w+$", tur, text[bas:son])) - self.kurum_sozcukleri:
                raw.append(Mention(bas, son, "external", ad=text[bas:son]))
        return _ayikla(raw, text)

    def _benzer_ad(self, tur: str, sozcukler: set, text: str, start: int, kaynak: str, known_ids: set) -> Optional[str]:
        """
        Adı birebir yazılmamış belge: aynı türde, sözcüklerinin en az dörtte üçü ortak olan ad. Tek sözcüklü
        adlar ("İş Kanunu", "Ana Yönetmeliği") bu ölçüyle yalnızca birebir aynıysa eşlenir.
        """
        puanlar: Dict[float, List[str]] = {}
        for mev_id, t, ad in self.ad_kumeleri:
            if t == tur and ad and mev_id in known_ids:
                puanlar.setdefault(len(ad & sozcukler) / len(ad | sozcukler), []).append(mev_id)
        en_iyi = max(puanlar, default=0.0)
        return self._sec(puanlar[en_iyi], text, start, kaynak) if en_iyi >= 0.75 else None


def _mevzuat_mi(m: "re.Match[str]", text: str) -> bool:
    """Dış anış bir mevzuatı mı gösteriyor? Resmî Gazete ve karar sayıları, mahkeme adı ve yalın "KHK" değildir."""
    if re.match(r"\s*Resm", text[m.end(): m.end() + 8]) or "Resm" in m.group(0) or m.group(0) == "KHK":
        return False
    if m.group(0).startswith("Anayasa"):
        return m.group(0) != "Anayasal" and not re.match(r"\s*(?:Mahkeme|Hukuk|Yargı)", text[m.end(): m.end() + 12])
    return not m.group(0)[0].isdigit() or bool(re.search(r"Kanun|KHK|Kararname|Yönetmeli|Tebliğ", text[m.start(): m.end() + 60]))


def _tur_koku(ad: str) -> str:
    low = tr_lower(ad)
    return next((k for k in ("kanun", "yönetmeli", "yönerge", "esas", "ilke", "tebli") if re.search(rf"\b{k}\w*\W*$", low)), "")


def _ad_sozcukleri(ad: str) -> set:
    """Belge adının ayırt edici sözcükleri; ekler farklı yazılabildiği için ilk altı harf alınır."""
    atla = {"ve", "ile", "veya", "ilişkin", "hakkında", "dair", "için", "usul", "esasları", "esaslar", "sayılı"}
    kok = {w if w.startswith("lisansüstü") else w[:6] for w in re.findall(r"[a-zçğıöşüâîû]+", tr_lower(ad).replace("ön lisans", "önlisans").replace("ana dal", "anadal").replace("yan dal", "yandal").replace("lisans üstü", "lisansüstü")) if w not in atla}
    kok = {"lisansüstü" if w.startswith("lisansüstü") else w for w in kok}
    return {w for w in kok if not re.match(r"kanun|yönetm|yönerg|esasla|ilkele|tebliğ", w)}


def _sabit_parca(desen: str) -> str:
    """Kalıpta geçmesi zorunlu en uzun kelimenin küçük harfli hâli (isteğe bağlı "hakkında / ilişkin / dair" alınmaz)."""
    duz = re.sub(r"\(\?:\(\?:\[hH\]akkında.*?\)\\s\+\)\?", "", desen).replace("[iİ]", "i").replace("[ıI]", "ı")
    return max(re.findall(r"[a-zçğıöşü]{4,}", duz), key=len, default="")


def _ayikla(raw: List[Mention], text: str) -> List[Mention]:
    for m in SELF_MENTION_REGEX.finditer(text):
        raw.append(Mention(m.start(), m.end(), "self"))
    for m in GENERIC_TYPE_REGEX.finditer(text):
        raw.append(Mention(m.start(), m.end(), "generic", generic_type=m.group(1).lower()))

    # Çakışanları ayıkla: önce uzun olan, eşit uzunlukta belge > öz > dış > genel
    priority = {"doc": 0, "self": 1, "external": 2, "generic": 3}
    raw.sort(key=lambda x: (-(x.end - x.start), priority[x.kind]))
    chosen: List[Mention] = []
    for cand in raw:
        if any(not (cand.end <= c.start or cand.start >= c.end) for c in chosen):
            continue
        chosen.append(cand)
    chosen.sort(key=lambda x: x.start)
    return chosen


# ============================================================================
# 2. İLİŞKİ TİPİ SINIFLANDIRMA
# ============================================================================

def classify_relation(sentence: str, source_title: str, cross_document: bool) -> RelationType:
    s = sentence.lower()
    t = (source_title or "").lower()
    if "dayanak" in t or "dayanılarak" in s or "dayanarak" in s:
        return "DAYANAK_ALIR"
    if any(w in s for w in ("saklıdır", "hariç", "uygulanmaz", "istisna", "aksine")):
        return "ISTISNA_GETIRIR"
    if "tanım" in t or "ifade eder" in s:
        return "KAVRAM_TANIMLAR"
    if re.search(r"\b(süre|yarıyıl|yıl|gün|ay|dönem|ortalama|kredi|sayı|oran|puan|yüzde|%)\w*", s) and re.search(r"\d|bir|iki|üç|dört|beş", s):
        return "SURE_VEYA_SAYI_BAGLAR"
    if any(w in s for w in ("usul", "esas", "belirlenir", "göre yapılır", "uyarınca", "çerçevesinde", "hükümlerine göre", "uygulanır")):
        return "USUL_BELIRLER"
    return "DAYANAK_ALIR" if cross_document else "USUL_BELIRLER"


def _sentence_around(text: str, start: int, end: int) -> str:
    left = max(text.rfind(". ", 0, start), text.rfind("; ", 0, start))
    right_candidates = [p for p in (text.find(". ", end), text.find("; ", end)) if p != -1]
    right = min(right_candidates) if right_candidates else len(text)
    return text[left + 1 if left != -1 else 0 : right + 1].strip()


# ============================================================================
# 3. ÇÖZÜMLEME
# ============================================================================

def build_article_id(prefix: str, kind: str, num: str, letter: Optional[str]) -> str:
    if kind in ("geçici", "gegici"):
        return f"madde:{prefix}_gm{num}"
    if kind == "ek":
        return f"madde:{prefix}_em{num}"
    if letter:
        suffix = {"Ç": "ch", "Ğ": "gh", "İ": "ih", "Ö": "oh", "Ş": "sh", "Ü": "uh"}.get(letter.upper(), letter.lower())
        return f"madde:{prefix}_m{num}{suffix}"
    return f"madde:{prefix}_m{num}"


def _doc_type_word(doc: Dict[str, Any]) -> str:
    ad = (doc.get("ad") or "").lower()
    if int(doc.get("norm_seviyesi") or 0) <= KANUN:
        return "kanun"
    if "yönetmeli" in ad:
        return "yönetmeli"
    if "yönerge" in ad:
        return "yönerge"
    return "esaslar"


def _metin_birimleri(madde: Dict[str, Any]) -> Iterable[Tuple[str, str, List[Tuple[int, str]]]]:
    """(fıkra no, metin, [(başlangıç, bent no)]): fıkra metni ve bentleri birlikte."""
    for fikra in madde.get("fikralar", []):
        metin = fikra.get("metin", "") or ""
        yerler: List[Tuple[int, str]] = [(0, "")]
        for b in fikra.get("bentler", []):
            metin += " " if metin else ""
            yerler.append((len(metin), str(b.get("bent_no", ""))))
            metin += " ".join(p for p in [f"{b.get('bent_no', '')}) {b.get('metin', '')}", *b.get("alt_bentler", [])] if p)
        yield str(fikra.get("fikra_no", 1)), metin, yerler


def _parca_haritasi(madde: Dict[str, Any]) -> Dict[str, set]:
    """Maddedeki fıkralar ve her fıkranın bentleri."""
    return {
        str(f.get("fikra_no", 1)): {str(b.get("bent_no", "")).lower() for b in f.get("bentler", [])}
        for f in madde.get("fikralar", [])
    }


def _yerlestir(p: Parca, harita: Dict[str, set], metin: str) -> Dict[str, Any]:
    """
    Atfın gösterdiği yer. Fıkra yazılmamışsa bendin bulunduğu tek fıkra alınır. Yer maddede yoksa işaretlenir;
    fıkraları numarasız yazılmış (tek parça) maddelerde yalnızca bendin metinde geçip geçmediğine bakılır.
    """
    fikra, bent = p.fikra, p.bent
    if bent and not fikra:
        sahip = [f for f, bentler in harita.items() if bent in bentler]
        fikra = sahip[0] if len(sahip) == 1 else ""
    yer: Dict[str, Any] = {"hedef_fikra": fikra, "hedef_bent": bent, "hedef_alt_bent": p.alt_bent}
    bent_yok = bool(bent) and not any(bent in b for b in harita.values()) and not re.search(rf"(?<!\w){re.escape(bent).replace('i', '[iı]')}\s*[).–-]", metin)
    if (len(harita) > 1 and fikra and fikra not in harita) or bent_yok:
        yer["yer_bulunamadi"] = True
    return {k: v for k, v in yer.items() if v}


# "Ek-1'de yer alan form", "(Ek-6)": belgenin kendi eki. "Ek 1 inci madde" ek maddedir, buraya girmez.
_EK_ANISI = re.compile(r"\b(?:EK|Ek|ek)\s?[-–:]?\s?(\d{1,2})(?!\d|[./]\d|\s*(?:inci|nci|üncü|uncu|ncı|ıncı|\.)?\s*(?:madde|MADDE|Madde|fıkra))\b")


# Kanun metinlerindeki "… sayılı Kanunun 40 ıncı maddesiyle, bu bentte yer alan … ibaresi … değiştirilmiştir" notları
_DEGISIKLIK_NOTU = re.compile(
    r"(?:değiştirilmiş|eklenmiş|yürürlükten\s+kaldırılmış|çıkarılmış|teselsül|yeniden\s+düzenlenmiş|işlenmiş|(?:bu|birinci|ikinci|üçüncü)\s+(?:fıkra|bent|madde|cümle)\w*\s+(?:yer\s+alan|birinci|ikinci|sonra))",
    re.IGNORECASE,
)

# Atfın hemen ardından gelen "… yer alan “x” ibaresi", "… aşağıdaki şekilde değiştirilmiştir": değiştirilen mevzuatın maddesidir
_BASKA_MEVZUAT_DEGISIKLIGI = re.compile(
    r"\W*(?:\w+\W+){0,4}?(?:yer\s+alan\s+[“\"”]|aşağıdaki\s+(?:şekilde\s+değiştiril|\w+\s+eklen)|[“\"][^”\"]{1,200}[”\"]\s+ibare(?!li)|\w+\s+sonra\s+gelmek\s+üzere)",
    re.IGNORECASE,
)


def _temel_kanun(documents: List[Dict[str, Any]], taniyici: Taniyici) -> Tuple[Optional[str], str]:
    """Alt normlarda numarasıyla en çok anılan kanun (ör. üniversitelerde 2547)."""
    metin = " ".join(
        m.get("tam_metin", "") for d in documents if d["norm_seviyesi"] > KANUN for m in d["maddeler"]
    )
    var = {d["mevzuat_id"] for d in documents}
    sayim = Counter({mid: len(re.findall(rf"\b{no}\b", metin)) for mid, no in taniyici.kanun_no.items() if mid in var})
    if not sayim or not sayim.most_common(1)[0][1]:
        return None, ""
    mid = sayim.most_common(1)[0][0]
    return mid, taniyici.kanun_no[mid]


def _dagitik_anislar(text: str, mentions: List[Mention], refs: List[MaddeAnisi]) -> List[MaddeAnisi]:
    """"A Yönetmeliğinin 23 üncü ve B Yönetmeliğinin 11 inci maddesi": ilk numarayı da madde atfı sayar."""
    ek: List[MaddeAnisi] = []
    for m, sonraki in zip(mentions, mentions[1:]):
        g = re.fullmatch(r"(['’]?\w{0,5}\s+)((?:(?:ek|geçici)\s+)?\d[^.;()]{0,60}?)\s*(?:,|ve|ile)\s*", text[m.end: sonraki.start])
        if g and "tarih" not in g.group(2) and not any(r.start < sonraki.start and r.end > m.end for r in refs):
            ek.extend(
                MaddeAnisi(m.end + len(g.group(1)), m.end + len(g.group(1)) + len(g.group(2)), a.maddeler)
                for a in madde_anislari(g.group(2) + " maddesi")[:1]
            )
    return sorted([*refs, *ek], key=lambda r: r.start)


@dataclass
class Bulunanlar:
    kenarlar: List[ResolvedGraphEdge]
    belge_atiflari: List[Dict[str, Any]]
    cozumlenemeyen: List[Dict[str, Any]]
    dis_atiflar: List[Dict[str, Any]]
    ic_atiflar: List[Dict[str, Any]]


def _dis_ad(ad: str) -> str:
    """Kütüphane dışı mevzuatın adı: "5434 sayılı Kanun" ya da metindeki ad."""
    ad = re.sub(r"\s+", " ", ad).strip()
    if m := re.match(r"(\d{1,5})\s*(?:sayılı)", ad, re.IGNORECASE):
        return f"{m.group(1)} sayılı mevzuat"
    if ad.startswith("Anayasa"):
        return "Anayasa"
    return re.sub(r"(Kanunu|Yönetmeliği|Yönergesi|Esasları|İlkeleri|Tebliği)\w*$", r"\1", ad)[:140]


def extract_edges_from_text(
    documents: List[Dict[str, Any]],
    valid_ids: set,
    prefix_of: Dict[str, str],
    level_of: Dict[str, int],
    taniyici: Taniyici,
) -> Bulunanlar:
    sonuc = Bulunanlar([], [], [], [], [])
    known_ids = set(prefix_of)
    type_of = {d["mevzuat_id"]: _doc_type_word(d) for d in documents}
    temel_kanun, temel_no = _temel_kanun(documents, taniyici)
    metinler = {m["madde_id"]: tr_lower(m.get("tam_metin", "")) for d in documents for m in d["maddeler"]}
    haritalar = {m["madde_id"]: _parca_haritasi(m) for d in documents for m in d["maddeler"]}

    for doc in documents:
        self_id = doc["mevzuat_id"]
        self_type = _doc_type_word(doc)
        sira = [m["madde_id"] for m in doc["maddeler"]]
        # Amaç, kapsam ve dayanak maddelerinde tek bir kanun anılıyorsa "53 üncü maddede gösterilen süre" gibi belgede
        # karşılığı olmayan numaralar o kanundadır
        dayanak: List[str] = []
        if level_of.get(self_id, 0) > KANUN:
            ilk = " ".join(m.get("tam_metin", "") for m in doc["maddeler"][:4])
            dayanak = list({m.mevzuat_id for m in taniyici.bul(ilk, known_ids, self_id) if m.kind == "doc" and level_of.get(m.mevzuat_id) == KANUN})
            dayanak = dayanak if len(dayanak) == 1 else []
        for konum, madde in enumerate(doc["maddeler"]):
            src_id = madde["madde_id"]
            baslik = madde.get("madde_basligi", "")
            ek_mi = madde.get("bolum") == "EKLER"
            last_named: Dict[str, str] = {}  # tür -> son anılan belge (madde içinde)
            son_hedef: Optional[Tuple[str, str]] = None  # "aynı madde"nin gösterdiği (madde, belge)
            for fikra_no, text, bent_yerleri in _metin_birimleri(madde):
                mentions = taniyici.bul(text, known_ids, self_id)
                refs = _dagitik_anislar(text, mentions, madde_anislari(text))

                def _kaynak_yeri(pos: int) -> Dict[str, str]:
                    bent = [b for a, b in bent_yerleri if a <= pos][-1]
                    return {"kaynak_fikra": fikra_no, **({"kaynak_bent": bent} if bent else {})}

                def _kenar(tgt: str, tgt_doc: str, ref: MaddeAnisi, parcalar: List[Parca], sentence: str) -> None:
                    yer = _kaynak_yeri(ref.start)
                    harita = haritalar.get(tgt, {})
                    sonuc.kenarlar.append(ResolvedGraphEdge(
                        kaynak_madde_id=src_id, hedef_madde_id=tgt, kaynak_mevzuat_id=self_id, hedef_mevzuat_id=tgt_doc,
                        iliski_tipi=classify_relation(sentence, baslik, tgt_doc != self_id),
                        atif_metni=sentence[:300], fikra_no=fikra_no, kaynak="metin_atfi",
                        yerler=[{**yer, **_yerlestir(p, harita, metinler.get(tgt, ""))} for p in (parcalar or [Parca()])],
                        yon=_direction(self_id, tgt_doc, level_of),
                    ))

                def _ic_atif(pos: int, p: Parca) -> None:
                    yer = _kaynak_yeri(pos)
                    hedef = _yerlestir(p, haritalar[src_id], metinler[src_id])
                    kendisi = hedef.get("hedef_fikra") == fikra_no and hedef.get("hedef_bent", "") in ("", yer.get("kaynak_bent", ""))
                    if hedef and not kendisi and not hedef.get("yer_bulunamadi"):
                        kayit = {"madde_id": src_id, **yer, **hedef}
                        if kayit not in sonuc.ic_atiflar[-40:]:
                            sonuc.ic_atiflar.append(kayit)

                # Madde numarası vermeyen belge anışları -> belge düzeyi atıf
                for men in mentions:
                    sentence = _sentence_around(text, men.start, men.end)
                    # Anıştan hemen sonra gelen madde atfı (arada başka bir belge anılmamışsa bu belgeye aittir)
                    sonrakiler = [
                        r for r in refs
                        if 0 <= r.start - men.end <= 60 and not any(men.end <= m.start < r.start for m in mentions)
                    ][:1]
                    if men.kind == "external" and men.ad and not _DEGISIKLIK_NOTU.search(sentence):
                        sonuc.dis_atiflar.append({
                            "kaynak_madde_id": src_id, "kaynak_mevzuat_id": self_id, "ad": _dis_ad(men.ad), "tam_ad": men.ad[:140],
                            "maddeler": [f"{t} {n}".strip() + (f"/{h}" if h else "") for r in sonrakiler for t, n, h, _ in r.maddeler],
                            "atif_metni": sentence[:300], **_kaynak_yeri(men.start),
                        })
                    if men.kind != "doc":
                        continue
                    last_named[type_of[men.mevzuat_id]] = men.mevzuat_id
                    if men.mevzuat_id != self_id and not sonrakiler:
                        sonuc.belge_atiflari.append({
                            "kaynak_madde_id": src_id, "kaynak_mevzuat_id": self_id, "hedef_mevzuat_id": men.mevzuat_id,
                            "iliski_tipi": classify_relation(sentence, baslik, True),
                            "atif_metni": sentence[:300], "fikra_no": fikra_no,
                        })

                # Eklerdeki "ikinci fıkra", "(b) bendi" anışları örnek metinlere aittir, ekin kendi bölümü değildir
                for pos, tur, p in ([] if ek_mi else ic_anislar(text, [(r.start, r.end) for r in refs])):
                    if tur == "bu" or (not tur and not p.fikra):
                        p = Parca(fikra_no, p.bent, p.alt_bent)
                    elif tur == "onceki":
                        if not fikra_no.isdigit() or fikra_no == "1":
                            continue
                        p = Parca(str(int(fikra_no) - 1), p.bent, p.alt_bent)
                    # Hemen önünde başka bir belge anılmışsa fıkra o belgeye aittir
                    if not any(m.kind != "self" and 0 <= pos - m.end <= 40 and "." not in text[m.end:pos] for m in mentions):
                        _ic_atif(pos, p)

                if not ek_mi:
                    for m in _EK_ANISI.finditer(text):
                        ek_id = f"madde:{prefix_of[self_id]}_ek{int(m.group(1))}"
                        dis = any(0 <= m.start() - a.end <= 40 and a.kind != "self" for a in mentions)
                        if ek_id in valid_ids and not dis:
                            _kenar(ek_id, self_id, MaddeAnisi(m.start(), m.end(), []), [], _sentence_around(text, m.start(), m.end()))

                for ref in refs:
                    sentence = _sentence_around(text, ref.start, ref.end)
                    # Ek formları ve örnek metinlerdeki "madde 5" belgenin 5. maddesi değildir
                    if ek_mi and not any(m.kind == "doc" and 0 <= ref.start - m.end <= 60 for m in mentions):
                        continue
                    if ref.bicim == "bu":
                        for p in ref.parcalar:
                            _ic_atif(ref.start, p)
                        continue
                    if ref.bicim == "komsu":
                        hedef_konum = konum + ref.yon
                        if 0 <= hedef_konum < len(sira):
                            _kenar(sira[hedef_konum], self_id, ref, ref.parcalar, sentence)
                        continue
                    if ref.bicim == "ayni":
                        if son_hedef and ref.parcalar:
                            _kenar(*son_hedef, ref, ref.parcalar, sentence)
                        continue

                    # Ref'ten önceki en yakın anış (aynı cümle içinde, en fazla 220 karakter geride)
                    sent_start = max(text.rfind(". ", 0, ref.start), text.rfind("; ", 0, ref.start))
                    prior = [
                        m for m in mentions
                        if m.end <= ref.start and m.start > sent_start and (ref.start - m.end <= 220 or ref.bicim == "basta")
                    ]
                    # "X sayılı ... Kanununun 73 üncü maddesi": tür adı, hemen önündeki dış kanuna aittir
                    if prior and prior[-1].kind == "generic" and len(prior) >= 2 and prior[-2].kind == "external" \
                            and prior[-1].start - prior[-2].end <= 3:
                        continue
                    target_doc: Optional[str] = self_id
                    if prior:
                        men = prior[-1]
                        if men.kind == "external":
                            continue
                        if men.kind == "doc":
                            target_doc = men.mevzuat_id
                        elif men.kind == "generic":
                            gt = men.generic_type or ""
                            gt = "yönetmeli" if gt.startswith("yönetmeli") else gt
                            if gt in last_named:
                                target_doc = last_named[gt]
                            elif gt == self_type:
                                target_doc = self_id
                            elif gt == "kanun" and temel_kanun and temel_no in text:
                                target_doc = temel_kanun
                            else:
                                continue
                    if not prefix_of.get(target_doc):
                        continue
                    if ref.ek in ("maddesiyle", "maddeleriyle") and target_doc != self_id and _DEGISIKLIK_NOTU.search(sentence):
                        continue  # değişikliği yapan kanun maddesi; atıf değil
                    # "8 inci maddesinde yer alan … ibaresi … değiştirilmiştir": başka bir mevzuatı değiştiren hüküm
                    if target_doc == self_id and not any(m.kind == "self" for m in prior[-1:]) and _BASKA_MEVZUAT_DEGISIKLIGI.match(text, ref.end):
                        continue
                    # Ceza kanunu suç listelerindeki "(madde 188)" biçimi, belge anılmadıkça belge içi atıf değildir
                    if ref.bicim == "basta" and not prior and text[max(0, ref.start - 1): ref.start] == "(":
                        continue

                    for sira_no, (kind, num, letter, yer) in enumerate(ref.maddeler):
                        def _bul(belge: str) -> Tuple[Optional[str], Parca]:
                            """Maddenin kimliği; "13/b-4" gibi yazımda harfli madde yoksa harf bent sayılır."""
                            tam = build_article_id(prefix_of[belge], kind, num, letter)
                            if tam in valid_ids:
                                return tam, yer
                            yalin = build_article_id(prefix_of[belge], kind, num, None)
                            if letter and yalin in valid_ids:
                                return yalin, Parca("", letter.replace("I", "ı").replace("İ", "i").lower(), yer.alt_bent)
                            return None, yer

                        tgt_doc = target_doc
                        tgt, parca = _bul(tgt_doc)
                        if tgt is None and target_doc == self_id:
                            # Belge içinde bulunmayan madde: maddede daha önce anılan belgeye, yoksa
                            # kütüphanenin temel kanununa bakılır. Kanun olmayan bir belgede "bu Kanunun"
                            # ifadesi, belgenin aktardığı kanun hükmündeki gibi temel kanunu gösterir.
                            bu_kanun = bool(re.search(r"\bbu Kanun", sentence))
                            cumledeki = [m.mevzuat_id for m in mentions if m.kind == "doc" and sent_start < m.start and m.end <= ref.start][-1:]
                            for alt_doc in list(dict.fromkeys(cumledeki + list(last_named.values())[::-1] + ([temel_kanun] if temel_kanun and level_of.get(self_id, 0) > KANUN else []) + dayanak)):
                                if alt_doc == self_id or alt_doc not in prefix_of:
                                    continue
                                alt, alt_parca = _bul(alt_doc)
                                if alt and (alt_doc != temel_kanun or alt_doc in cumledeki or alt_doc in dayanak or temel_no in madde.get("tam_metin", "") or kind or bu_kanun):
                                    tgt, tgt_doc, parca = alt, alt_doc, alt_parca
                                    break
                        # Listeden sonra yazılan fıkra / bent, listenin son maddesine aittir
                        parcalar = ref.parcalar if ref.parcalar and sira_no == len(ref.maddeler) - 1 else [parca]
                        if tgt == src_id:
                            for p in parcalar:
                                _ic_atif(ref.start, p)
                            continue
                        if tgt is None:
                            sonuc.cozumlenemeyen.append({
                                "kaynak_madde_id": src_id, "aranan": build_article_id(prefix_of[tgt_doc], kind, num, letter),
                                "hedef_mevzuat_id": tgt_doc, "atif_metni": sentence[:200],
                            })
                            continue
                        son_hedef = (tgt, tgt_doc)
                        _kenar(tgt, tgt_doc, ref, parcalar, sentence)
    return sonuc


def _direction(src_doc: str, dst_doc: str, level_of: Dict[str, int]) -> str:
    if src_doc == dst_doc:
        return "belge_ici"
    ls, ld = level_of.get(src_doc, YONERGE), level_of.get(dst_doc, YONERGE)
    if ld < ls:
        return "ust_norma"
    if ld > ls:
        return "alt_norma"
    return "ayni_seviye"


# ============================================================================
# 4. UZMAN EŞLEMELERİ (metinde madde numarasıyla geçmeyen uygulama bağları)
# ============================================================================
# Kütüphane tanımındaki `madde_baglari` listesinden gelir: [kaynak_madde_id, hedef_madde_id, iliski_tipi].
# Atıf metni olarak kaynak maddenin gerçek metni kullanılır; hiçbir alıntı uydurulmaz. Kimliklerden biri
# kütüphanede yoksa eşleme atlanır.


def build_expert_edges(
    article_by_id: Dict[str, Dict[str, Any]],
    mevzuat_of: Dict[str, str],
    level_of: Dict[str, int],
    madde_baglari: Iterable[Iterable[str]],
) -> Tuple[List[ResolvedGraphEdge], List[Tuple[str, str]]]:
    edges: List[ResolvedGraphEdge] = []
    skipped: List[Tuple[str, str]] = []
    for src, dst, rel in madde_baglari:
        if src not in article_by_id or dst not in article_by_id:
            skipped.append((src, dst))
            continue
        src_doc, dst_doc = mevzuat_of[src], mevzuat_of[dst]
        edges.append(
            ResolvedGraphEdge(
                kaynak_madde_id=src,
                hedef_madde_id=dst,
                kaynak_mevzuat_id=src_doc,
                hedef_mevzuat_id=dst_doc,
                iliski_tipi=rel,
                atif_metni=(article_by_id[src].get("tam_metin") or "")[:300],
                fikra_no="1",
                kaynak="uzman_eslemesi",
                yon=_direction(src_doc, dst_doc, level_of),
            )
        )
    return edges, skipped


# ============================================================================
# 5. BELGE HİYERARŞİSİ
# ============================================================================

def build_document_hierarchy(
    documents: List[Dict[str, Any]],
    edges: List[ResolvedGraphEdge],
    doc_level_refs: List[Dict[str, Any]],
    level_of: Dict[str, int],
    belge_ustleri: Dict[str, List[str]],
) -> List[Dict[str, Any]]:
    """Her belge için, atıf yaptığı daha üst seviyedeki belgeleri (dayanakları) çıkarır."""
    uppers: Dict[str, Counter] = defaultdict(Counter)
    for e in edges:
        if level_of.get(e.hedef_mevzuat_id, 9) < level_of.get(e.kaynak_mevzuat_id, 9):
            uppers[e.kaynak_mevzuat_id][e.hedef_mevzuat_id] += 1
    for r in doc_level_refs:
        if level_of.get(r["hedef_mevzuat_id"], 9) < level_of.get(r["kaynak_mevzuat_id"], 9):
            uppers[r["kaynak_mevzuat_id"]][r["hedef_mevzuat_id"]] += 1
    known = {d["mevzuat_id"] for d in documents}
    for child, parents in belge_ustleri.items():  # metinde dayanağı yazmayan belgeler
        if child in known and not uppers[child]:
            for parent in parents:
                if parent in known:
                    uppers[child][parent] += 0  # uzman eşlemesi (metinde atıf sayısı 0)
    result = []
    for d in sorted(documents, key=lambda x: (x["norm_seviyesi"], x["mevzuat_id"])):
        mid = d["mevzuat_id"]
        result.append(
            {
                "mevzuat_id": mid,
                "norm_seviyesi": d["norm_seviyesi"],
                "ust_normlar": [
                    {"mevzuat_id": u, "atif_sayisi": c, "kaynak": "metin_atfi" if c else "uzman_eslemesi"}
                    for u, c in uppers[mid].most_common()
                ],
            }
        )
    return result


# ============================================================================
# ANA AKIŞ
# ============================================================================

def run_citation_extraction(documents: List[Dict[str, Any]], tanim: Dict[str, Any]) -> Dict[str, Any]:
    """İşlenmiş belgeler ve kütüphane tanımından atıf grafını (citations_graph.json içeriği) üretir."""
    article_by_id: Dict[str, Dict[str, Any]] = {}
    mevzuat_of: Dict[str, str] = {}
    prefix_of: Dict[str, str] = {}
    level_of: Dict[str, int] = {}
    for d in documents:
        level_of[d["mevzuat_id"]] = int(d["norm_seviyesi"])
        for m in d["maddeler"]:
            article_by_id[m["madde_id"]] = m
            mevzuat_of[m["madde_id"]] = d["mevzuat_id"]
        if d.get("madde_prefix"):
            prefix_of[d["mevzuat_id"]] = d["madde_prefix"]
            continue
        first_id = d["maddeler"][0]["madde_id"] if d["maddeler"] else ""
        mm = re.match(r"madde:(.+?)_(?:m|em|gm)\d|madde:(.+?)_giris$", first_id)
        if mm:
            prefix_of[d["mevzuat_id"]] = mm.group(1) or mm.group(2)
    valid_ids = set(article_by_id)
    taniyici = Taniyici(
        [b for b in tanim["belgeler"] if f"mevzuat:{b['belge_id']}" in level_of], tanim.get("kurum_adlari") or []
    )

    bulunan = extract_edges_from_text(documents, valid_ids, prefix_of, level_of, taniyici)
    text_edges, doc_level_refs, unresolved = bulunan.kenarlar, bulunan.belge_atiflari, bulunan.cozumlenemeyen
    expert_edges, skipped = build_expert_edges(article_by_id, mevzuat_of, level_of, tanim.get("madde_baglari") or [])

    # Tekilleştirme: aynı (kaynak, hedef) çiftinde metin atfı uzman eşlemesine tercih edilir
    merged: Dict[Tuple[str, str], ResolvedGraphEdge] = {}
    for e in expert_edges + text_edges:
        onceki = merged.get((e.kaynak_madde_id, e.hedef_madde_id))
        yerler = [*(onceki.yerler if onceki else []), *e.yerler]
        e.yerler = [y for n, y in enumerate(yerler) if y not in yerler[:n]]
        merged[(e.kaynak_madde_id, e.hedef_madde_id)] = e
    final_edges = sorted(merged.values(), key=lambda e: (e.kaynak_madde_id, e.hedef_madde_id))

    # Belge düzeyi atıfları tekilleştir
    seen_doc_refs = set()
    doc_refs_unique = []
    for r in doc_level_refs:
        key = (r["kaynak_madde_id"], r["hedef_mevzuat_id"])
        if key not in seen_doc_refs:
            seen_doc_refs.add(key)
            doc_refs_unique.append(r)

    hierarchy = build_document_hierarchy(documents, final_edges, doc_refs_unique, level_of, tanim.get("belge_ustleri") or {})

    return {
        "surum": 3,
        "olusturma_zamani": datetime.now().isoformat(timespec="seconds"),
        "yontem": "metin içi atıf çözümleme + uzman eşlemeleri",
        "belge_sayisi": len(documents),
        "toplam_taranan_madde": len(article_by_id),
        "toplam_cozumlenen_atif_kenari": len(final_edges),
        "iliski_tipi_dagilimi": dict(Counter(e.iliski_tipi for e in final_edges)),
        "kaynak_dagilimi": dict(Counter(e.kaynak for e in final_edges)),
        "yon_dagilimi": dict(Counter(e.yon for e in final_edges)),
        "belgeler": [
            {
                "mevzuat_id": d["mevzuat_id"],
                "ad": d["ad"],
                "kisa_ad": d.get("kisa_ad") or d["ad"],
                "norm_turu": d["norm_turu"],
                "norm_seviyesi": d["norm_seviyesi"],
                "degistirilemez": bool(d.get("degistirilemez")),
                "madde_sayisi": len(d["maddeler"]),
            }
            for d in sorted(documents, key=lambda x: (x["norm_seviyesi"], x["mevzuat_id"]))
        ],
        "belge_hiyerarsisi": hierarchy,
        "edges": [e.model_dump() for e in final_edges],
        "belge_atiflari": doc_refs_unique,
        "cozumlenemeyen_atiflar": unresolved,
        "dis_atiflar": bulunan.dis_atiflar,
        "ic_atiflar": bulunan.ic_atiflar,
        "iliskiler": [],
        "atlanan_uzman_eslemeleri": [list(s) for s in skipped],
    }
