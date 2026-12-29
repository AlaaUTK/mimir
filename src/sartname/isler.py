"""
Şartname modülünün ortak iş altyapısı (src/sartname/isler.py): LLM hız sınırı, arka plan işleri ve
maddeleri paketler hâlinde paralel işleme.
"""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import threading
import time
import unicodedata
from contextlib import contextmanager, nullcontext
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, Iterator, List, Tuple

import httpx

from src.agents.llm_client import EvrenLLMClient
from src.utils.text_excerpt import tr_lower

logger = logging.getLogger("mevzuat.sartname")

# Aynı anda açık LLM isteği, bütün şartnameler ve işler için ortak: Evren API fazlasını 429 ile reddeder
PARALEL_GRUP = 3
_LLM_SIRASI = threading.Semaphore(PARALEL_GRUP)
# 429 gelince beklenecek süreler (sn); sunucu Retry-After bildirirse o kullanılır (en fazla 60 sn)
HIZ_SINIRI_BEKLEME = (5.0, 15.0, 30.0)


class SartnameBulunamadi(LookupError):
    mesaj = "Şartname bulunamadı; silinmiş olabilir."


class IslemHatasi(ValueError):
    """İstenen işlem yapılamadı; mesaj kullanıcıya gösterilir."""


class TeklifBulunamadi(SartnameBulunamadi):
    mesaj = "Teklif bulunamadı; silinmiş olabilir."


class DegisiklikBulunamadi(SartnameBulunamadi):
    mesaj = "Karşılaştırma bulunamadı; silinmiş olabilir."


def hiz_sinirina_uy(cagri: Callable[[], Any], siraya_gir: bool = True) -> Any:
    """
    LLM çağrısını ortak sınır içinde yapar; hız sınırına (429) takılırsa bekleyip yeniden dener.
    siraya_gir=False: kullanıcının başında beklediği tek çağrı için, arka plan işlerinin sırasını beklemez.
    """
    for bekleme in (*HIZ_SINIRI_BEKLEME, None):
        try:
            with _LLM_SIRASI if siraya_gir else nullcontext():
                return cagri()
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 429 or bekleme is None:
                raise
            bildirilen = exc.response.headers.get("retry-after", "")
            time.sleep(min(float(bildirilen), 60.0) if bildirilen.isdigit() else bekleme)


# ---------------------------------------------------------------- alıntı doğrulama
def sade(metin: str) -> str:
    """Karşılaştırma için: küçük harf, yalnızca harf, rakam ve % (satır sonu, tırnak ve boşluk farkı önemsiz)."""
    return re.sub(r"[^0-9a-zçğıöşüâîû%]+", "", tr_lower(metin))


def alinti_var_mi(alinti: str, kaynak: str) -> bool:
    a = sade(alinti)
    return len(a) >= 4 and a in sade(kaynak)


def sayilar(metin: str) -> set:
    return set(re.findall(r"\d+(?:[.,]\d+)*", metin))


def etiket(metin: str) -> str:
    """Modelin "[k3]" ya da " K3 " yazdığı etiketi "K3" yapar."""
    return metin.strip(" []").upper()


# ---------------------------------------------------------------- tireli madde kodları ("603-b1")
def _katla(metin: str) -> str:
    """Küçük harf, aksansız: "503-ÉCL1" -> "503-ecl1"."""
    return "".join(c for c in unicodedata.normalize("NFD", tr_lower(metin)) if not unicodedata.combining(c))


def _kod_sade(metin: str) -> str:
    return re.sub(r"[\s.\-–_/]+", "", _katla(metin))


def kod_uyanlar(sorgu: str, nolar: List[str]) -> List[int]:
    """
    Sorgunun tamamı bir madde koduysa uyan maddelerin sıraları. "603 b1", "603b1", "Madde 603-B1" aynı koddur;
    "603" ya da "603 b" altındaki bütün kodları getirir. Harfli numarada "c 3.5.1" ve "C3.5" de tanınır.
    Yalnızca rakam ve noktadan oluşan numaralara bakılmaz.
    """
    q = _kod_sade(re.sub(r"^\s*(?:madde|article|art)\b\.?", "", _katla(sorgu)).strip(" .?!:"))
    harfli = re.fullmatch(r"([a-zçğış]{1,3})[\s.]?(\d+(?:\.\d+)*)", re.sub(r"^\s*(?:madde|article|art)\b\.?\s*", "", _katla(sorgu)).strip(" .?!:"))
    if harfli:
        h = harfli.group(1) + harfli.group(2)
        if bulunan := [i for i, no in enumerate(nolar) if "-" not in no and (_katla(no) == h or _katla(no).startswith(h + "."))]:
            return bulunan
    if not re.match(r"\d{2}|[a-z]+\d", q):
        return []
    sade_nolar = {i: _kod_sade(no) for i, no in enumerate(nolar) if "-" in no}

    def uyar(i: int, k: str) -> bool:
        if not k.startswith(q):
            return False
        # "603-1" yazınca "603-10" gelmesin: rakam ortasından bölünmez; tire yerinden ("603" -> "603-01") bölünür
        tireler = {len(_kod_sade(nolar[i][:t.start()])) for t in re.finditer("-", nolar[i])}
        return len(q) in tireler | {len(k)} or not (q[-1].isdigit() and k[len(q)].isdigit())

    return [i for i, k in sade_nolar.items() if uyar(i, k)]


def cumledeki_kodlar(metin: str, nolar: List[str]) -> List[int]:
    """Cümlede adı geçen tireli kodların ve harfli numaraların sıraları ("603 b1 ne diyor?"). Yalnızca rakamlı kodda ("201-4") tire aranır."""
    m = _katla(metin)
    bulunan = []
    for i, no in enumerate(nolar):
        if "-" in no:
            k = _katla(no)
            ayrac = r"\s*[-–]\s*" if re.fullmatch(r"[\d-]+", k) else r"[\s.\-–_/]*"
            if re.search(r"(?<![0-9a-z])" + ayrac.join(map(re.escape, k.split("-"))) + r"(?![0-9a-z])", m):
                bulunan.append(i)
        elif h := re.fullmatch(r"([^\W\d_]+)([\d.]+)", _katla(no)):
            if re.search(rf"(?<![0-9a-z]){h.group(1)}[\s.]?{re.escape(h.group(2))}(?![0-9a-z]|\.\d)", m):
                bulunan.append(i)
    return bulunan


class IsMixin:
    """`SartnameStore`'un arka plan işleri. Bir şartnamede aynı adlı iş aynı anda bir kez çalışır."""

    def _is_durumu(self, sid: str, ad: str) -> str:
        """Süren işin ilerleme yazısı; iş yoksa boş."""
        with self._kilit:
            return self._isler.get((sid, ad), "")

    def _is_baslat(self, sid: str, ad: str, ilk: str, govde: Callable[[Callable[[str], None]], None],
                   hata_yaz: Callable[[str], None]) -> bool:
        """
        govde(ilerle) arka planda çalışır. Beklenmeyen hatada hata_yaz(mesaj) çağrılır. İş kaydı, son
        yazımdan sonra kaldırılır; ekran "bitti"yi gördüğünde sonuç da hazırdır.
        """
        anahtar = (sid, ad)
        with self._kilit:
            self._oku(sid)
            if anahtar in self._isler:
                return False
            self._isler[anahtar] = ilk

        def ilerle(metin: str) -> None:
            with self._kilit:
                if anahtar in self._isler:
                    self._isler[anahtar] = metin

        def calis() -> None:
            try:
                govde(ilerle)
            except SartnameBulunamadi:
                pass  # iş sürerken silindi
            except Exception as exc:  # noqa: BLE001 - iş parçacığı sessizce ölmesin
                logger.warning("Şartname işi yarıda kaldı (%s, %s): %s", sid, ad, exc, exc_info=not isinstance(exc, (httpx.HTTPError, RuntimeError)))
                try:
                    hata_yaz(str(exc) if isinstance(exc, IslemHatasi) else
                             "İşlem yarıda kaldı. Yapay zekâ servisi yanıt vermemiş olabilir; biraz sonra yeniden deneyin.")
                except (SartnameBulunamadi, OSError):
                    pass
            finally:
                with self._kilit:
                    self._isler.pop(anahtar, None)

        threading.Thread(target=calis, daemon=True, name=f"{ad}-{sid}").start()
        return True

    @contextmanager
    def _llm_ac(self) -> Iterator[Any]:
        llm = self._llm or EvrenLLMClient()
        try:
            yield llm
        finally:
            if self._llm is None:
                llm.close()

    def _paralel(self, paketler: Iterable[Any], islem: Callable[[Any], Any], bitti: Callable[[Any, Any], None]) -> int:
        """
        Paketleri paralel işler; her sonuç için bitti(paket, sonuc) kilit altında çağrılır. Bir paketin
        hatası diğerlerini durdurmaz; başarısız paket sayısı döner. Şartname silinirse durur.
        """
        sira = iter(list(paketler))
        hatalar: List[Any] = []
        silindi = threading.Event()

        def calis() -> None:
            while not silindi.is_set():
                with self._kilit:
                    paket = next(sira, None)
                if paket is None:
                    return
                try:
                    sonuc = hiz_sinirina_uy(lambda: islem(paket))  # noqa: B023
                except Exception as exc:  # noqa: BLE001
                    logger.warning("Paket işlenemedi: %s", exc)
                    hatalar.append(paket)
                    continue
                try:
                    with self._kilit:
                        bitti(paket, sonuc)
                except SartnameBulunamadi:
                    silindi.set()

        isciler = [threading.Thread(target=calis, daemon=True) for _ in range(PARALEL_GRUP)]
        for t in isciler:
            t.start()
        for t in isciler:
            t.join()
        if silindi.is_set():
            raise SartnameBulunamadi()
        return len(hatalar)


class KayitMixin:
    """Şartnameye bağlı kayıtlar: <şartname>/<klasör>/<kimlik>/kayit.json ve yüklenen dosya."""

    _KAYIT_HATALARI = {"teklifler": TeklifBulunamadi, "degisiklikler": DegisiklikBulunamadi}

    def _kayit_yolu(self, sid: str, klasor: str, kid: str) -> Path:
        if not re.fullmatch(r"[0-9a-f]{8}", kid or ""):
            raise self._KAYIT_HATALARI[klasor](kid)
        return self._yol(sid) / klasor / kid

    def _kayit_oku(self, sid: str, klasor: str, kid: str) -> Dict[str, Any]:
        with self._kilit:
            self._oku(sid)
            try:
                return json.loads((self._kayit_yolu(sid, klasor, kid) / "kayit.json").read_text(encoding="utf-8"))
            except FileNotFoundError:
                raise self._KAYIT_HATALARI[klasor](kid) from None

    def _kayit_yaz(self, sid: str, klasor: str, kayit: Dict[str, Any]) -> None:
        with self._kilit:
            hedef = self._kayit_yolu(sid, klasor, kayit["id"]) / "kayit.json"
            if not hedef.parent.exists():
                raise self._KAYIT_HATALARI[klasor](kayit["id"])
            gecici = hedef.with_suffix(".tmp")
            gecici.write_text(json.dumps(kayit, ensure_ascii=False), encoding="utf-8")
            os.replace(gecici, hedef)

    def _kayitlar(self, sid: str, klasor: str) -> List[Dict[str, Any]]:
        """Bütün kayıtlar, en yenisi başta."""
        with self._kilit:
            self._oku(sid)
            yol = self._yol(sid) / klasor
            kayitlar = [self._kayit_oku(sid, klasor, d.name) for d in yol.iterdir() if (d / "kayit.json").exists()] if yol.is_dir() else []
        return sorted(kayitlar, key=lambda k: k["yuklenme"], reverse=True)

    def _kayit_sil(self, sid: str, klasor: str, kid: str) -> None:
        with self._kilit:
            self._kayit_oku(sid, klasor, kid)
            shutil.rmtree(self._kayit_yolu(sid, klasor, kid))


def bol(liste: List[Any], adet: int) -> List[List[Any]]:
    return [liste[i:i + adet] for i in range(0, len(liste), adet)]


Tablo = Tuple[str, List[Tuple[str, int]], List[List[Any]]]
Kayit = Dict[str, Any]
