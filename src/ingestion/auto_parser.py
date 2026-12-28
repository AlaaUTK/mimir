"""
Otomatik ayrıştırma: biçimi önceden bilinmeyen belge için satırları onarır, uygun düzeni seçer ve sonucu
denetler. Düzenler: "MADDE" düzeni → numaralı esaslar → başlıklara göre bölümler.
"""

from __future__ import annotations

import re
import unicodedata
from pathlib import Path
from typing import Any, Dict, List, Tuple

from src.ingestion.document_parser import (
    MADDE_REGEX,
    PARAGRAF,
    FikraItem,
    MaddeItem,
    MevzuatStateMachineParser,
    clean_raw_lines,
    read_raw_document,
)
from src.ingestion.ek_okuyucu import ekleri_oku, govdeyi_ayir
from src.library import levels
from src.library.store import madde_secimi

# PDF yazı tipi eşlemesinden gelen yanlış karakterler ve görünmez denetim karakterleri
_KARAKTER = {0x0D74: "i", 0x206D: None, 0x200B: None, 0x00AD: None, 0xFEFF: None, 0x00A0: " "}
# Formül yazı tipiyle yazılmış harfler ("𝑁𝑜𝑡") düz harfe çevrilir
_KARAKTER.update({k: unicodedata.normalize("NFKC", chr(k)) for k in range(0x1D400, 0x1D800) if unicodedata.normalize("NFKC", chr(k)) != chr(k)})

_GEVSEK_MADDE = re.compile(
    r"^(GEÇİCİ\s+MADDE|Geçici\s+Madde|EK\s+MADDE|Ek\s+Madde|MADDE|Madde)\s*(?:[-–]\s*)?(\d{1,4}(?:\s*/\s*[A-Za-zÇĞİÖŞÜçğıöşü])?)\s*[-–—.:]*\s*(.*)$"
)
# Harfleri aralıklı basılmış madde başlığı ("M ADDE 1 4 -")
_DAGINIK_MADDE = re.compile(r"^(?=M ?A ?D ?D ?E )(?!MADDE )[MADE ]+ (\d) ?(\d?)(?=\s*[-–—])")
_YALNIZ_NUMARA = re.compile(r"^(?:(?:\d{1,2}|[a-zçğıöşü])\s*[.)]|(?:GEÇİCİ |EK )?MADDE)$")
_BASLIK = re.compile(r"^(?:(?:\d{1,2}(?:\.\d{1,2})*|[A-ZÇĞİÖŞÜ])\s*[.)\-–]+\s*)?[A-ZÇĞİÖŞÜ][^.;!?]{2,110}:?$")
_NUMARALI = re.compile(r"^(?:\d{1,2}(?:\.\d{1,2})*|[A-ZÇĞİÖŞÜ])\s*[.)\-–]+\s*[A-ZÇĞİÖŞÜ]")
# Mevzuat Bilgi Sistemi'nde kanun metninin sonuna eklenen değişiklik ve yürürlük listeleri
_SON_TABLO = re.compile(
    r"SAYILI\s+KANUN\w*\s+(?:EK\s+VE\s+)?DEĞİŞİKLİK\s+GETİREN|İŞLENEMEYEN\s+HÜKÜMLER|"
    r"YÜRÜRLÜĞE\s+GİRİŞ\s+TARİH\w*\s+GÖSTER|DEĞİŞİKLİK\s+YAPAN\s+(?:MEVZUAT|DÜZENLEME)"
)
BOLUM_EN_AZ, BOLUM_EN_COK = 350, 2600


def satirlari_onar(satirlar: List[str]) -> List[str]:
    """Ayrık aksanları birleştirir, bozuk karakterleri düzeltir, tek başına kalan sıra numarasını metne ekler."""
    out: List[str] = []
    bekleyen = ""
    for s in satirlar:
        isaret = PARAGRAF if s.startswith(PARAGRAF) else ""
        s = unicodedata.normalize("NFC", s.lstrip(PARAGRAF).translate(_KARAKTER)).strip()
        s = re.sub(r"\s+([\u0300-\u036f])", r"\1", s)
        s = _DAGINIK_MADDE.sub(r"MADDE \1\2", unicodedata.normalize("NFC", s))
        if not s:
            continue
        if bekleyen:
            s, bekleyen = f"{bekleyen} {s}", ""
        elif _YALNIZ_NUMARA.match(s):
            bekleyen = isaret + s
            continue
        else:
            s = isaret + s
        out.append(s)
    if bekleyen:
        out.append(bekleyen)
    return out


def _madde_satirlarini_duzelt(satirlar: List[str]) -> List[str]:
    """
    'MADDE 5', 'MADDE3-(1)', 'MADDE 9: (1)' yazımlarını 'MADDE 5 –' biçimine getirir. Metin içi anışlar
    ve değişiklik tabloları madde sanılmasın diye yalnızca sıradaki numara kabul edilir.
    """
    son = {"m": 0, "g": 0, "e": 0}
    out = []
    for s in satirlar:
        m = _GEVSEK_MADDE.match(s)
        if m:
            tur = {"g": "g", "e": "e"}.get(m.group(1)[0].lower(), "m")
            no = int(re.match(r"\d+", m.group(2)).group(0))
            kalan = m.group(3)
            kati = MADDE_REGEX.match(s)
            # "MADDE 27: (1) …" biçimi madde başlığıdır; belgede bir iki numara atlanmış olabilir
            baslik_mi = m.group(1).isupper() and kalan.startswith("(1)") and son[tur] < no <= son[tur] + 3
            if kati or baslik_mi or (no == son[tur] + 1 and (not kalan or kalan[0] in "(\"“" or kalan[0].isupper())):
                son[tur] = max(son[tur], no)
                if not kati:
                    s = f"{m.group(1)} {m.group(2)} – {kalan}".rstrip()
        out.append(s)
    return out


def _son_tabloyu_at(satirlar: List[str]) -> List[str]:
    """Metnin ikinci yarısında başlayan değişiklik / yürürlük listelerini madde metnine karıştırmaz."""
    for i in range(len(satirlar) // 2, len(satirlar)):
        if _SON_TABLO.search(" ".join(satirlar[i : i + 2]).replace(PARAGRAF, "")) and not (
            MADDE_REGEX.match(satirlar[i].lstrip(PARAGRAF)) or re.search(r"yürütür\s*\.?$", satirlar[i])
        ):
            return satirlar[:i]
    return satirlar


def _tekrarlari_adlandir(maddeler: List[MaddeItem]) -> int:
    """Belgede aynı madde numarası iki kez kullanılmışsa ikincisi kaybolmasın diye ayrı kimlik verir."""
    gorulen: Dict[str, int] = {}
    tekrar = 0
    for m in maddeler:
        gorulen[m.madde_id] = n = gorulen.get(m.madde_id, 0) + 1
        if n > 1 and len(m.tam_metin.strip()) >= 40:
            m.madde_id = f"{m.madde_id}t{n}"
            m.madde_no = f"{m.madde_no} ({n}. kez)"
            tekrar += 1
    return tekrar


def bolumlere_ayir(satirlar: List[str], prefix: str) -> List[MaddeItem]:
    """Madde numarası olmayan metni başlıklardan, uzun bölümleri paragraf sonlarından böler."""
    bolumler: List[Tuple[str, List[str]]] = []
    baslik, govde = "", []

    def _kapat() -> None:
        nonlocal govde
        if govde:
            bolumler.append((baslik, govde))
        govde = []

    for s in satirlar:
        uzunluk = sum(len(g) + 1 for g in govde)
        onceki_bitti = not govde or govde[-1][-1:] in ".:;!?”\")"
        baslik_mi = bool(_BASLIK.match(s)) and len(s) <= 110 and (s.isupper() or s.endswith(":") or bool(_NUMARALI.match(s)))
        if baslik_mi and onceki_bitti and (uzunluk >= BOLUM_EN_AZ or not govde):
            _kapat()
            baslik = s.rstrip(":").strip()
            govde = [s]
            continue
        if uzunluk >= BOLUM_EN_COK and onceki_bitti:
            _kapat()
        govde.append(s)
    _kapat()

    maddeler = []
    for n, (ad, g) in enumerate(bolumler, start=1):
        fikralar: List[str] = []
        for s in g:
            if fikralar and not re.match(r"^(?:[•\-–●▪]|\(?\d{1,2}(?:\.\d{1,2})*[.)]|[a-zçğıöşü]\))", s) and fikralar[-1][-1:] not in ".:;":
                fikralar[-1] = f"{fikralar[-1]} {s}"
            else:
                fikralar.append(s)
        maddeler.append(MaddeItem(
            madde_id=f"madde:{prefix}_m{n}", bolum="METİN", madde_no=f"Bölüm {n}", madde_basligi=ad[:110],
            fikralar=[FikraItem(fikra_no=i, metin=f) for i, f in enumerate(fikralar, start=1)],
        ))
    return maddeler


def _harf(metin: str) -> int:
    return sum(c.isalnum() for c in metin)


def _kapsama(maddeler: List[MaddeItem], satirlar: List[str]) -> float:
    toplam = sum(_harf(s) for s in satirlar)
    return (sum(_harf(m.tam_metin) + _harf(m.madde_basligi) for m in maddeler) / toplam) if toplam else 0.0


def eksik_numaralar(madde_nolari: List[str]) -> List[int]:
    nolar = sorted({int(m.group(1)) for n in madde_nolari if (m := re.match(r"^Madde (\d+)", n))})
    return [n for n in range(1, nolar[-1]) if n not in nolar] if nolar else []


def belge_ayristir(yol: Path, belge: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """
    Kütüphane tanımındaki bir belgeyi işler. Dönüş: (belge JSON'u, rapor). `ayristirma` "otomatik" değilse
    belirtilen düzen olduğu gibi kullanılır.
    """
    bicim = belge.get("ayristirma") or "otomatik"
    meta = {
        "mevzuat_id": f"mevzuat:{belge['belge_id']}", "madde_prefix": belge["madde_prefix"],
        "ad": belge["ad"], "kisa_ad": belge.get("kisa_ad") or belge["ad"], "norm_turu": belge.get("norm_turu") or "Mevzuat",
        "norm_seviyesi": int(belge["norm_seviyesi"]), "degistirilemez": bool(belge.get("degistirilemez")),
        "yururluk_tarihi": belge.get("yururluk_tarihi"), "kaynak_dosya": belge["dosya"],
        "ocr": bool(belge.get("ocr")), "baslik_duzeltmeleri": belge.get("baslik_duzeltmeleri") or {},
        "mulga_ayikla": bool(belge.get("mulga_ayikla")),
        "kurum_adlari": belge.get("kurum_adlari") or [],
        "sayfa_satirlari": belge.get("sayfa_satirlari") or [],
        "parse_mode": bicim if bicim != "otomatik" else "standard",
    }
    uyarilar: List[str] = []
    otomatik = bicim in ("otomatik", "bolumler")
    ham = read_raw_document(yol, font_filter=not meta["ocr"], paragraf_isaretle=otomatik)
    onay: List[str] = []
    if not otomatik:
        doc = MevzuatStateMachineParser(meta).parse_lines(clean_raw_lines(ham, doc_title=meta["ad"], kurum_adlari=meta["kurum_adlari"], sayfa_satirlari=meta["sayfa_satirlari"]))
        kullanilan = bicim
    else:
        isaretli = satirlari_onar(ham)
        govde, onay, ek_var = govdeyi_ayir([s.lstrip(PARAGRAF) for s in isaretli])
        onarilmis = _son_tabloyu_at(isaretli[: len(govde)])
        ekler = ekleri_oku(yol, meta["madde_prefix"], satirlari_onar, meta["kurum_adlari"]) if ek_var and meta["norm_seviyesi"] > levels.KANUN else []
        temiz = clean_raw_lines(onarilmis, doc_title=meta["ad"], kurum_adlari=meta["kurum_adlari"], sayfa_satirlari=meta["sayfa_satirlari"])
        paragraf_baslari = [i for i, s in enumerate(temiz) if s.startswith(PARAGRAF)]
        temiz = [s.lstrip(PARAGRAF) for s in temiz]
        ayristirici = MevzuatStateMachineParser(meta)
        kullanilan, maddeler = "bolumler", []
        if bicim == "otomatik":
            satirlar = ayristirici._preprocess_colon_titles(_madde_satirlarini_duzelt(temiz))  # noqa: SLF001
            aday = ayristirici._parse_standard_mevzuat_lines(satirlar, paragraf_baslari)  # noqa: SLF001
            if len(aday) >= 2 and (_kapsama(aday, temiz) >= 0.5 or len(aday) >= 8):
                kullanilan, maddeler = "standard", aday
            else:
                aday = ayristirici._parse_numbered_items(temiz)  # noqa: SLF001
                esas = [m for m in aday if not m.madde_id.endswith("_giris")]
                giris = sum(len(m.tam_metin) for m in aday if m.madde_id.endswith("_giris"))
                toplam = sum(len(m.tam_metin) for m in aday) or 1
                if len(esas) >= 4 and giris <= 0.4 * toplam and max(len(m.tam_metin) for m in esas) <= 4000:
                    kullanilan, maddeler = "numbered_items", aday
        ham_maddeler = list(maddeler) if kullanilan == "standard" else []
        if kullanilan == "standard" and meta["norm_seviyesi"] <= levels.UST_KURUM:
            maddeler = ayristirici.mulga_ayikla(maddeler)
        elif kullanilan == "standard":
            ham_maddeler = []
            tekrar = _tekrarlari_adlandir(maddeler)
            if tekrar:
                uyarilar.append(f"{tekrar} madde numarası belgede birden çok kez kullanılmış.")
        if kullanilan == "bolumler":
            maddeler = bolumlere_ayir(temiz, meta["madde_prefix"])
            uyarilar.append("Belgede madde düzeni yok; metin başlıklarına göre bölümlere ayrıldı.")
        ayiklanan = {m.madde_id for m in ham_maddeler} - {m.madde_id for m in maddeler}
        doc = ayristirici.belge_sozlugu(ayristirici._finalize(maddeler + ekler))  # noqa: SLF001
        if ayiklanan:
            doc["yururlukte_olmayan"] = sorted(ayiklanan)
        if onay:
            doc["onay_bilgisi"] = " ".join(onay)
        ham_harf = sum(_harf(s) for s in onarilmis)
        islenen = sum(_harf(m["tam_metin"]) + _harf(m["madde_basligi"]) for m in doc["maddeler"] if m["bolum"] != "EKLER")
        if ham_harf and islenen / ham_harf < 0.75:
            uyarilar.append(f"Dosyadaki metnin %{round(100 * islenen / ham_harf)}'i maddelere girdi (ekler, tablolar ya da dipnotlar dışarıda kalmış olabilir).")
    toplam_madde = len(doc["maddeler"])
    # Yürürlükten kaldırılan maddeler ayıklandığı için üst normlarda numara boşluğu olağandır
    if meta["norm_seviyesi"] > levels.UST_KURUM and bicim == "otomatik":
        eksik = eksik_numaralar([m["madde_no"] for m in doc["maddeler"]])
        if eksik:
            uyarilar.append("Atlanan madde numaraları: " + ", ".join(map(str, eksik[:15])) + (" …" if len(eksik) > 15 else ""))
    if belge.get("kapsam") == "secili":
        secim = madde_secimi(str(belge.get("secili_maddeler") or ""))
        onek = f"madde:{belge['madde_prefix']}_"
        doc["kapsam_disi"] = [m["madde_id"] for m in doc["maddeler"] if m["madde_id"].removeprefix(onek) not in secim]
        doc["maddeler"] = [m for m in doc["maddeler"] if m["madde_id"].removeprefix(onek) in secim]
        bulunan = {m["madde_id"].removeprefix(onek) for m in doc["maddeler"]}
        if len(secim) <= 200 and secim - bulunan:
            uyarilar.append(f"Seçilen {len(secim - bulunan)} madde belgede bulunamadı.")
    if not doc["maddeler"]:
        uyarilar.append("Belgeden hiç madde çıkarılamadı.")
    return doc, {"bicim": kullanilan, "madde": len(doc["maddeler"]), "toplam_madde": toplam_madde, "uyarilar": uyarilar}
