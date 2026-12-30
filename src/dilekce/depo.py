"""Öğrencinin dilekçeleri (src/dilekce/depo.py): `data/users/<id>/dilekceler/D-0001.json`; yalnızca sahibi görür."""

from __future__ import annotations

import json
import os
import re
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List

MAX_DILEKCE = 200
_KIMLIK = re.compile(r"^D-\d{4,6}$")
DURUMLAR = {"TASLAK": "Taslak", "VERILDI": "Okula verildi", "SONUCLANDI": "Sonuçlandı"}


class DilekceHatasi(ValueError):
    """Kullanıcıya gösterilecek hata."""


class DilekceYok(DilekceHatasi):
    pass


def simdi() -> str:
    return datetime.now().isoformat(timespec="seconds")


class DilekceDeposu:
    def __init__(self, klasor: Path) -> None:
        self.klasor = Path(klasor)
        self._kilit = threading.RLock()

    def _yol(self, kimlik: str) -> Path:
        if not _KIMLIK.match(kimlik or ""):
            raise DilekceYok("Dilekçe bulunamadı.")
        return self.klasor / f"{kimlik}.json"

    def _yaz_dosya(self, yol: Path, veri: Dict[str, Any]) -> None:
        self.klasor.mkdir(parents=True, exist_ok=True)
        gecici = yol.with_suffix(".yaziliyor")
        gecici.write_text(json.dumps(veri, ensure_ascii=False, indent=1), encoding="utf-8")
        os.replace(gecici, yol)

    def oku(self, kimlik: str) -> Dict[str, Any]:
        with self._kilit:
            try:
                return json.loads(self._yol(kimlik).read_text(encoding="utf-8"))
            except (OSError, ValueError) as exc:
                if isinstance(exc, DilekceHatasi):
                    raise
                raise DilekceYok("Dilekçe bulunamadı.") from exc

    def listele(self) -> List[Dict[str, Any]]:
        sonuc = []
        with self._kilit:
            for yol in self.klasor.glob("D-*.json"):
                try:
                    d = json.loads(yol.read_text(encoding="utf-8"))
                except (OSError, ValueError):
                    continue
                sonuc.append({k: d.get(k) for k in ("id", "konu", "konu_id", "konu_adi", "durum", "olusturma", "guncelleme", "verilme", "eksikler")})
        return sorted(sonuc, key=lambda d: d["guncelleme"] or "", reverse=True)

    def yer_var_mi(self) -> None:
        if self.klasor.is_dir() and sum(1 for _ in self.klasor.glob("D-*.json")) >= MAX_DILEKCE:
            raise DilekceHatasi(f"En fazla {MAX_DILEKCE} dilekçe saklanabilir. Kullanmadıklarınızı silin.")

    def ekle(self, veri: Dict[str, Any]) -> Dict[str, Any]:
        with self._kilit:
            self.yer_var_mi()
            sayac = self.klasor / "sayac.txt"  # silinen dilekçenin numarası yeniden verilmez
            try:
                son = int(sayac.read_text(encoding="utf-8"))
            except (OSError, ValueError):
                son = max((int(y.stem[2:]) for y in self.klasor.glob("D-*.json")), default=0)
            d = {"id": f"D-{son + 1:04d}", "durum": "TASLAK", "verilme": "", "sonuc": "", "olusturma": simdi(), "guncelleme": simdi(), **veri}
            self._yaz_dosya(self._yol(d["id"]), d)
            sayac.write_text(str(son + 1), encoding="utf-8")
            return d

    def guncelle(self, kimlik: str, alanlar: Dict[str, Any]) -> Dict[str, Any]:
        with self._kilit:
            d = {**self.oku(kimlik), **alanlar, "guncelleme": simdi()}
            self._yaz_dosya(self._yol(kimlik), d)
            return d

    def sil(self, kimlik: str) -> None:
        with self._kilit:
            self.oku(kimlik)
            self._yol(kimlik).unlink()

    # ---------------------------------------------------------------- öğrencinin kendi bilgileri
    def bilgiler(self) -> Dict[str, str]:
        try:
            return json.loads((self.klasor / "bilgilerim.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return {}

    def bilgileri_kaydet(self, bilgiler: Dict[str, str]) -> None:
        with self._kilit:
            if bilgiler:
                self._yaz_dosya(self.klasor / "bilgilerim.json", bilgiler)
            else:
                (self.klasor / "bilgilerim.json").unlink(missing_ok=True)
