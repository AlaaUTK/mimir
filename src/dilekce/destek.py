"""
Öğrenci desteği (src/dilekce/destek.py): okul çalışanlarının öğrenci tarafı için hazırladığı içerik.

Kütüphane başına tek dosya (`data/app/destek/<kütüphane>.json`): dilekçe konularının ayarı (makam, istenen belgeler, not),
okulun eklediği konular, sık sorulanlar ve öğrencilerin birime ilettiği sorular. Adını gizleyen öğrencinin kimliği personele
gösterilmez; yalnızca yanıtın kendisine dönebilmesi için kayıtta durur.
"""

from __future__ import annotations

import json
import os
import re
import threading
from pathlib import Path
from typing import Any, Callable, Dict, List

from src.dilekce.depo import DilekceHatasi, DilekceYok, simdi
from src.dilekce.konular import KONU_KIMLIKLERI

MAX_OZEL_KONU, MAX_SSS, MAX_SORU, MAX_BEKLEYEN = 40, 100, 5000, 5
_BOS: Dict[str, Any] = {"sayac": 0, "konular": {}, "ozel": [], "sss": [], "sorular": []}


class DestekDeposu:
    def __init__(self, klasor: Path) -> None:
        self.klasor = Path(klasor)
        self._kilit = threading.RLock()

    def _yol(self, kutuphane: str) -> Path:
        if not re.fullmatch(r"[\w-]{1,80}", kutuphane or ""):
            raise DilekceYok("Kütüphane bulunamadı.")
        return self.klasor / f"{kutuphane}.json"

    def oku(self, kutuphane: str) -> Dict[str, Any]:
        yol = self._yol(kutuphane)
        with self._kilit:
            if not yol.exists():
                return json.loads(json.dumps(_BOS))
            return {**json.loads(json.dumps(_BOS)), **json.loads(yol.read_text(encoding="utf-8"))}

    def _degistir(self, kutuphane: str, islem: Callable[[Dict[str, Any]], Any]) -> Any:
        with self._kilit:
            veri = self.oku(kutuphane)
            sonuc = islem(veri)
            yol = self._yol(kutuphane)
            yol.parent.mkdir(parents=True, exist_ok=True)
            gecici = yol.with_suffix(".yaziliyor")
            gecici.write_text(json.dumps(veri, ensure_ascii=False, indent=1), encoding="utf-8")
            os.replace(gecici, yol)
            return sonuc

    @staticmethod
    def _yeni(veri: Dict[str, Any], on_ek: str) -> str:
        veri["sayac"] += 1
        return f"{on_ek}{veri['sayac']}"

    @staticmethod
    def _bul(liste: List[Dict[str, Any]], kimlik: str) -> Dict[str, Any]:
        kayit = next((x for x in liste if x["id"] == kimlik), None)
        if kayit is None:
            raise DilekceYok("Kayıt bulunamadı; silinmiş olabilir.")
        return kayit

    # ---------------------------------------------------------------- dilekçe konuları
    def konu_kaydet(self, kutuphane: str, kimlik: str, alanlar: Dict[str, Any], kim: str) -> str:
        ortak = {k: alanlar[k] for k in ("makam", "belgeler", "not", "acik")} | {"guncelleyen": kim, "tarih": simdi()}

        def islem(v: Dict[str, Any]) -> str:
            if kimlik in KONU_KIMLIKLERI:
                v["konular"][kimlik] = ortak
                return kimlik
            if not alanlar["ad"].strip():
                raise DilekceHatasi("Konunun adını yazın.")
            ozel = {k: alanlar[k] for k in ("ad", "aciklama", "sorular")} | ortak
            if kimlik:
                self._bul(v["ozel"], kimlik).update(ozel)
                return kimlik
            if len(v["ozel"]) >= MAX_OZEL_KONU:
                raise DilekceHatasi(f"En fazla {MAX_OZEL_KONU} konu eklenebilir.")
            v["ozel"].append({"id": self._yeni(v, "o"), **ozel})
            return v["ozel"][-1]["id"]
        return self._degistir(kutuphane, islem)

    def konu_sil(self, kutuphane: str, kimlik: str) -> None:
        """Okulun eklediği konuyu siler; hazır konuda okulun ayarını kaldırır."""
        def islem(v: Dict[str, Any]) -> None:
            if kimlik in KONU_KIMLIKLERI:
                v["konular"].pop(kimlik, None)
            else:
                v["ozel"].remove(self._bul(v["ozel"], kimlik))
        self._degistir(kutuphane, islem)

    # ---------------------------------------------------------------- sık sorulanlar
    def sss_kaydet(self, kutuphane: str, kimlik: str, soru: str, cevap: str, kim: str) -> None:
        if not soru.strip() or not cevap.strip():
            raise DilekceHatasi("Soruyu ve cevabını yazın.")
        alanlar = {"soru": soru.strip(), "cevap": cevap.strip(), "guncelleyen": kim, "tarih": simdi()}

        def islem(v: Dict[str, Any]) -> None:
            if kimlik:
                self._bul(v["sss"], kimlik).update(alanlar)
            elif len(v["sss"]) >= MAX_SSS:
                raise DilekceHatasi(f"En fazla {MAX_SSS} soru eklenebilir.")
            else:
                v["sss"].append({"id": self._yeni(v, "s"), **alanlar})
        self._degistir(kutuphane, islem)

    def sss_sil(self, kutuphane: str, kimlik: str) -> None:
        self._degistir(kutuphane, lambda v: v["sss"].remove(self._bul(v["sss"], kimlik)))

    # ---------------------------------------------------------------- öğrencinin ilettiği sorular
    def soru_ilet(self, kutuphane: str, user: Dict[str, Any], soru: str, asistan_cevabi: str, adimla: bool) -> None:
        if not soru.strip():
            raise DilekceHatasi("Sorunuzu yazın.")

        def islem(v: Dict[str, Any]) -> None:
            bekleyen = [s for s in v["sorular"] if s["user_id"] == user["id"] and s["durum"] == "BEKLIYOR"]
            if any(s["soru"] == soru.strip() for s in bekleyen):
                raise DilekceHatasi("Bu soruyu zaten ilettiniz; yanıt gelince burada göreceksiniz.")
            if len(bekleyen) >= MAX_BEKLEYEN:
                raise DilekceHatasi(f"Yanıt bekleyen {MAX_BEKLEYEN} sorunuz var. Yanıtlar gelince yeni soru iletebilirsiniz.")
            if len(v["sorular"]) >= MAX_SORU:
                raise DilekceHatasi("Soru kutusu dolu. Lütfen ilgili birime doğrudan başvurun.")
            v["sorular"].append({
                "id": self._yeni(v, "q"), "user_id": user["id"], "gonderen": user["full_name"] if adimla else "", "eposta": user["email"] if adimla else "",
                "soru": soru.strip(), "asistan_cevabi": asistan_cevabi.strip(), "tarih": simdi(), "durum": "BEKLIYOR", "yanit": "", "yanitlayan": "", "yanit_tarihi": "",
            })
        self._degistir(kutuphane, islem)

    def soru_yanitla(self, kutuphane: str, kimlik: str, yanit: str, kim: str) -> None:
        if not yanit.strip():
            raise DilekceHatasi("Yanıtı yazın.")

        def islem(v: Dict[str, Any]) -> None:
            self._bul(v["sorular"], kimlik).update(yanit=yanit.strip(), yanitlayan=kim, yanit_tarihi=simdi(), durum="YANITLANDI")
        self._degistir(kutuphane, islem)

    def soru_sil(self, kutuphane: str, kimlik: str) -> None:
        self._degistir(kutuphane, lambda v: v["sorular"].remove(self._bul(v["sorular"], kimlik)))

    def sorularim(self, kutuphane: str, user_id: int) -> List[Dict[str, Any]]:
        alan = ("id", "soru", "tarih", "durum", "yanit", "yanitlayan", "yanit_tarihi")
        return [{k: s[k] for k in alan} for s in reversed(self.oku(kutuphane)["sorular"]) if s["user_id"] == user_id]
