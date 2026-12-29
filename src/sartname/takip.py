"""Uygunluk takibi (src/sartname/takip.py): her gereksinim için durum, sorumlu ve not; Excel listesi."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional

from src.sartname.excel import excel_yaz
from src.sartname.extractor import TUR_ADLARI
from src.sartname.isler import IslemHatasi

TAKIP_DURUMLARI = {
    "KARSILIYOR": "Karşılıyoruz", "KISMEN": "Kısmen karşılıyoruz",
    "KARSILAMIYOR": "Karşılamıyoruz", "SORULACAK": "Sorulacak",
}


class TakipMixin:
    def takip_guncelle(self, sid: str, idler: List[str], durum: Optional[str] = None,
                       sorumlu: Optional[str] = None, aciklama: Optional[str] = None) -> Dict[str, Any]:
        """Verilen alanları seçilen gereksinimlerde değiştirir; None verilen alan olduğu gibi kalır."""
        if durum and durum not in TAKIP_DURUMLARI:
            raise IslemHatasi("Uygunluk durumu geçersiz.")
        with self._kilit:
            belge = self._oku(sid)
            gecerli = {g["id"] for g in belge["gereksinimler"]}
            if not idler or any(i not in gecerli for i in idler):
                raise IslemHatasi("Gereksinim bulunamadı; sayfayı yenileyin.")
            takip = belge.setdefault("takip", {})
            for i in idler:
                k = takip.get(i) or {"durum": "", "sorumlu": "", "not": ""}
                for alan, deger in (("durum", durum), ("sorumlu", sorumlu), ("not", aciklama)):
                    if deger is not None:
                        k[alan] = deger.strip()
                k["guncelleme"] = datetime.now().isoformat(timespec="seconds")
                if k["durum"] or k["sorumlu"] or k["not"]:
                    takip[i] = k
                else:
                    takip.pop(i, None)
            self._yaz(belge)
            return takip


def grup_bilgisi(belge: Dict[str, Any]) -> Dict[str, Dict[str, str]]:
    """{madde kimliği: {ad, yuklenici}}; şartname bölünmediyse boş."""
    g = belge["gruplama"]
    gruplar = {x["id"]: {"ad": x["ad"], "yuklenici": x["yuklenici"]} for x in g["gruplar"]}
    return {m: gruplar[a["grup"]] for m, a in g["atama"].items()}


def madde_yeri(m: Dict[str, Any]) -> str:
    return m["no"] or m["baslik"]


def takip_excel(belge: Dict[str, Any]) -> bytes:
    maddeler = {m["id"]: m for m in belge["maddeler"]}
    gruplar, takip = grup_bilgisi(belge), belge["takip"]
    bos = {"durum": "", "sorumlu": "", "not": ""}
    satirlar, ozet = [], {}
    for g in belge["gereksinimler"]:
        m, t = maddeler[g["madde_id"]], takip.get(g["id"], bos)
        grup = gruplar.get(m["id"], {"ad": "", "yuklenici": ""})
        satirlar.append([
            madde_yeri(m), m["sayfa"] or "", grup["ad"], grup["yuklenici"], TUR_ADLARI[g["tur"]], g["ozet"], g["deger"], g["alinti"],
            "" if g["dogrulandi"] else "Kontrol edin", TAKIP_DURUMLARI.get(t["durum"], "Değerlendirilmedi"), t["sorumlu"], t["not"],
        ])
        for ad in dict.fromkeys(("Tümü", grup["ad"] or "Tümü")):
            s = ozet.setdefault(ad, {k: 0 for k in ("", *TAKIP_DURUMLARI)})
            s[t["durum"]] += 1
    ozet_satirlari = []
    for ad, s in ozet.items():
        toplam = sum(s.values())
        ozet_satirlari.append([ad, toplam, *(s[k] for k in TAKIP_DURUMLARI), s[""], round(100 * (toplam - s[""]) / toplam)])
    return excel_yaz([
        ("Uygunluk", [("Madde", 10), ("Sayfa", 7), ("Alt sistem", 24), ("Alt yüklenici", 20), ("Tür", 18), ("Gereksinim", 55), ("Değer", 18),
                      ("Şartnamedeki ifade", 50), ("Alıntı kontrolü", 14), ("Durum", 20), ("Sorumlu", 20), ("Not", 40)], satirlar),
        ("Özet", [("Alt sistem", 34), ("Gereksinim", 12), *((ad, 16) for ad in TAKIP_DURUMLARI.values()),
                  ("Değerlendirilmedi", 17), ("Değerlendirilen %", 17)], ozet_satirlari),
    ])
