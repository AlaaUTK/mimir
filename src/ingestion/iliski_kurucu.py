"""
İlişkili maddeler: birbirine atıf yapmadan aynı konuyu düzenleyen madde çiftleri.

İki adımda kurulur. Madde vektörlerinin benzerliği geniş bir aday listesi verir; benzerlik tek başına yeterli
değildir (iki ayrı merkezin "Müdürün görevleri" maddeleri de çok benzer), bu yüzden dil modeli her çifti okuyup
karar verir ve ortak konuyu yazar. Kararlar iki maddenin metnine bağlı olarak önbellekte saklanır, yeniden
işlemede yalnızca değişen maddeler sorulur. Modele ulaşılamazsa yalnızca çok benzer çiftler "doğrulanmadı"
işaretiyle alınır; işleme durmaz.

Amaç, kapsam, dayanak, tanımlar, yürürlük
ve yürütme gibi her belgede aynı kalıpla yazılan maddeler alınmaz. Bu bağlar atıf değildir: grafta ayrı `iliskiler`
listesinde durur, etki zincirine ve etki puanına girmez.

Bağ türleri: `ayni_kural` (birinin kuralı değişirse diğerine de bakılmalı), `paralel` (aynı işlemin başka bir
öğrenci grubu ya da belge için yazılmış karşılığı).
"""

from __future__ import annotations

import hashlib
import json
import logging
import re
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any, Callable, Dict, List, Literal, Sequence, Set, Tuple

from pydantic import BaseModel, Field

from src.library.tanima import tr_lower

logger = logging.getLogger("mevzuat.kutuphane")

ESIK = {"ust_norm": 0.74, "ayni_konu": 0.77, "belge_ici": 0.80}
AZAMI = {"ust_norm": 4, "ayni_konu": 4, "belge_ici": 2}  # madde başına, en benzerden başlayarak
MODELSIZ_ESIK = 0.88
GRUP = 8  # bir istekte sorulan çift
PARALEL_ISTEK = 8
METIN_SINIRI = 1100

_KALIP_BASLIK = re.compile(
    r"^\W*(?:\d+\W*)?(?:amaç|kapsam|dayanak|hukuki dayanak|tanım|kısaltma|yürürlü|yürütme|hüküm bulunma|"
    r"(?:bu )?(?:yönerge|yönetmelik|usul|esas)\w*\s*(?:ve esas\w*\s*)?(?:de|te)?\s*hüküm bulunma|diğer hüküm|son hüküm|yürürlükten kaldır|ilkeler$)"
)
_KALIP_METIN = re.compile(
    r"yürürlüğe girer|hükümlerini\s.{0,90}yürütür|hüküm bulunmayan|dayanılarak hazırlan|yürürlükten kaldırılmıştır|"
    r"(?:yönerge|yönetmelik|esaslar)\w*\s*(?:nin|ın|in)?\s*amacı"
)


def kalip_madde_mi(madde: Dict[str, Any]) -> bool:
    """Her belgede aynı biçimde yazılan, konu taşımayan madde mi?"""
    metin = tr_lower(madde.get("tam_metin", ""))
    return bool(_KALIP_BASLIK.search(tr_lower(madde.get("madde_basligi", "")))) or (len(metin) < 420 and bool(_KALIP_METIN.search(metin)))


def aday_ciftler(documents: List[Dict[str, Any]], ids: Sequence[str], matris: Any, atifli: Set[Tuple[str, str]],
                 esik: Dict[str, float], azami: Dict[str, int]) -> List[Dict[str, Any]]:
    import numpy as np

    bilgi = {m["madde_id"]: (d["mevzuat_id"], int(d["norm_seviyesi"])) for d in documents for m in d["maddeler"]}
    sira = [i for i, mid in enumerate(ids) if mid in bilgi]
    konulu = {m["madde_id"] for d in documents for m in d["maddeler"] if not kalip_madde_mi(m)}
    sira = [i for i in sira if ids[i] in konulu]
    if len(sira) < 2:
        return []
    kimlik = [ids[i] for i in sira]
    M = np.asarray(matris)[sira]
    belge = np.array([bilgi[k][0] for k in kimlik])
    seviye = np.array([bilgi[k][1] for k in kimlik])
    out: Dict[Tuple[str, str], Dict[str, Any]] = {}
    for i, mid in enumerate(kimlik):
        skor = M @ M[i]
        skor[i] = -1.0
        ayni = belge == belge[i]
        for tur, uygun in (("ust_norm", ~ayni & (seviye < seviye[i])), ("ayni_konu", ~ayni & (seviye == seviye[i])), ("belge_ici", ayni)):
            adaylar = np.where(uygun & (skor >= esik[tur]))[0]
            for j in adaylar[np.argsort(-skor[adaylar])][: azami[tur]]:
                a, b = (mid, kimlik[j]) if tur == "ust_norm" or mid < kimlik[j] else (kimlik[j], mid)
                if (a, b) in atifli or (b, a) in atifli:
                    continue
                out[(a, b)] = {
                    "kaynak_madde_id": a, "hedef_madde_id": b, "kaynak_mevzuat_id": bilgi[a][0], "hedef_mevzuat_id": bilgi[b][0],
                    "tur": tur, "skor": round(float(skor[j]), 3),
                }
    return sorted(out.values(), key=lambda x: (x["kaynak_madde_id"], -x["skor"], x["hedef_madde_id"]))


# ----------------------------------------------------------------------
# Çiftlerin denetimi
# ----------------------------------------------------------------------
class CiftKarari(BaseModel):
    no: int = Field(description="Çiftin numarası")
    ortak_konu: str = Field(description="İki maddenin ortak düzenlediği somut konu, en fazla 8 kelime; yoksa boş")
    karar: Literal["AYNI_KURAL", "PARALEL", "YOK"]


class CiftKararlari(BaseModel):
    kararlar: List[CiftKarari]


ISTEM = """Mevzuat uzmanısın. Sana numaralı madde çiftleri verilir. Her çift için A ve B'yi oku, ortak düzenledikleri somut konuyu yaz ve karar ver:

- AYNI_KURAL: İki madde aynı kişiler ya da aynı iş için aynı konuda kural koyuyor (şart, süre, sınır, yetki, usul). Birinin kuralı değişirse diğerine de bakmak gerekir. Üst normdaki kural ile onu uygulayan alt düzenleme buna girer.
- PARALEL: Aynı işlem farklı bir öğrenci/personel grubu, program türü ya da dönem için düzenlenmiş (ör. yan dalda ve çift ana dalda ilişik kesme; lisansta ve lisansüstünde kayıt dondurma). Biri diğerini bağlamaz ama birlikte gözden geçirmek yararlıdır.
- YOK: Yalnızca biçim, başlık ya da genel sözcükler benziyor. İki ayrı birimin, merkezin veya kurulun kuruluşu, müdürü, görevleri, toplanması ve personeli ortak konu DEĞİLDİR. İçindekiler, form ve soru metinleri de YOK'tur.

Metinde yazmayan bir bağ kurma; emin değilsen YOK seç. Her çift için bir karar döndür."""
_ISTEM_OZETI = hashlib.sha1((ISTEM + str(METIN_SINIRI)).encode("utf-8")).hexdigest()[:8]


def _cift_anahtari(a: str, b: str) -> str:
    return hashlib.sha1(f"{_ISTEM_OZETI}\n{a}\n{b}".encode("utf-8")).hexdigest()[:20]


def ciftleri_denetle(adaylar: List[Dict[str, Any]], metin_of: Dict[str, str], onbellek: Dict[str, List[str]], llm: Any,
                     ilerleme: Callable[[int, int], None] = lambda n, toplam: None) -> int:
    """
    Adaylara `bag` ve `konu` yazar; yanıt alınamayan çiftlerde alanlar yazılmaz. Yeni kararlar `onbellek`e
    eklenir. Art arda hata veren serviste kalan gruplar sorulmaz. Yeni sorulan çift sayısını döndürür.
    """
    anahtar = [_cift_anahtari(metin_of[c["kaynak_madde_id"]], metin_of[c["hedef_madde_id"]]) for c in adaylar]
    yeni = [i for i, k in enumerate(anahtar) if k not in onbellek]
    gruplar = [yeni[i: i + GRUP] for i in range(0, len(yeni), GRUP)]
    hata = [0]

    def _sor(grup: List[int]) -> Dict[int, List[str]]:
        if hata[0] >= PARALEL_ISTEK:
            return {}
        istem = "\n\n".join(
            f"### ÇİFT {n}\nA) {metin_of[adaylar[i]['kaynak_madde_id']]}\nB) {metin_of[adaylar[i]['hedef_madde_id']]}" for n, i in enumerate(grup, start=1)
        )
        try:
            yanit = llm.generate_structured_output(ISTEM, istem, CiftKararlari, thinking=False)
            hata[0] = 0
        except Exception as exc:  # noqa: BLE001 - bir grubun yanıtı alınamazsa diğerleri sürer
            hata[0] += 1
            logger.warning("İlişkili madde denetimi yanıt vermedi: %s", type(exc).__name__)
            return {}
        return {grup[k.no - 1]: [k.karar, k.ortak_konu.strip()[:90]] for k in yanit.kararlar if 1 <= k.no <= len(grup)}

    with ThreadPoolExecutor(PARALEL_ISTEK) as havuz:
        for n, sonuc in enumerate(havuz.map(_sor, gruplar), start=1):
            onbellek.update({anahtar[i]: k for i, k in sonuc.items()})
            ilerleme(min(n * GRUP, len(yeni)), len(yeni))
    for c, k in zip(adaylar, anahtar):
        if k in onbellek:
            c["bag"], c["konu"] = onbellek[k][0].lower(), onbellek[k][1]
    return len(yeni)


def iliskileri_kur(documents: List[Dict[str, Any]], graf: Dict[str, Any], ids: Sequence[str], matris: Any, onbellek_yolu: Path,
                   llm: Any = None, ilerleme: Callable[[int, int], None] = lambda n, toplam: None) -> List[Dict[str, Any]]:
    """Birbirine atıf yapmayan ama aynı konuyu düzenleyen madde çiftleri. Üst norm bağlarında hedef üst maddedir."""
    atifli = {(e["kaynak_madde_id"], e["hedef_madde_id"]) for e in graf["edges"]}
    adaylar = aday_ciftler(documents, ids, matris, atifli, ESIK, AZAMI)
    if llm is not None and adaylar:
        metin_of = {
            m["madde_id"]: f"[{d.get('kisa_ad') or d['ad']}] {m.get('madde_no', '')} {m.get('madde_basligi', '')}: {(m.get('tam_metin') or '')[:METIN_SINIRI]}"
            for d in documents for m in d["maddeler"]
        }
        try:
            onbellek = json.loads(onbellek_yolu.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            onbellek = {}
        ciftleri_denetle(adaylar, metin_of, onbellek, llm, ilerleme)
        onbellek_yolu.write_text(json.dumps(onbellek, ensure_ascii=False), encoding="utf-8")
    out = []
    for c in adaylar:
        if c.get("bag") == "yok" or ("bag" not in c and c["skor"] < MODELSIZ_ESIK):
            continue
        out.append(c if "bag" in c else {**c, "bag": "ayni_kural", "konu": "", "dogrulanmadi": True})
    return out
