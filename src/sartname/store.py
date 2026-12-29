"""
Kullanıcının şartnameleri (src/sartname/store.py): saklama, arka planda işleme ve arama.

Her şartname data/users/<id>/sartnameler/<kimlik>/ altında durur:
    kaynak.<uzantı>   yüklenen dosya
    belge.json        ad, tür, durum, maddeler, gereksinimler ve alt sistemler
    vektor.npy        madde vektörleri (satır sırası = madde sırası)

Yükleme sırasında yalnızca maddelere ayırma yapılır (hızlı, yerel). Vektörler ve gereksinimler arka
planda hazırlanır. Yarıda kalan işlem (sunucu kapandı, servis yanıt vermedi) "devam" ile sürer;
tamamlanan maddeler yeniden işlenmez.
"""

from __future__ import annotations

import json
import logging
import math
import os
import re
import shutil
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

import httpx
import numpy as np

from src.agents.llm_client import EvrenLLMClient
from src.ingestion.embedding_builder import embed_texts
from src.sartname.degisiklik import DegisiklikMixin
from src.sartname.extractor import gereksinim_cikar, gruplara_bol
from src.sartname.grouper import (
    GENEL,
    GENEL_AD,
    MAX_GRUP,
    alt_sistemleri_belirle,
    atama_paketleri,
    maddeleri_ata,
)
from src.sartname.isler import PARALEL_GRUP, IslemHatasi, IsMixin, KayitMixin, SartnameBulunamadi, cumledeki_kodlar, hiz_sinirina_uy, kod_uyanlar
from src.sartname.parser import (
    ayrim_uyarisi,
    DESTEKLENEN_UZANTILAR,
    TURLER,
    SartnameOkunamadi,
    maddelere_ayir,
    satirlari_oku,
    tur_tahmin,
)
from src.sartname.ocr import OcrMixin
from src.sartname.risk import RiskMixin
from src.sartname.soru import SoruMixin
from src.sartname.takip import TakipMixin
from src.sartname.teklif import TeklifMixin
from src.utils.text_excerpt import relevant_excerpt, stems, tr_lower

logger = logging.getLogger("mevzuat.sartname")

MAX_SARTNAME = 100
ARAMA_ADAY = 24
_KIMLIK = re.compile(r"^[0-9a-f]{12}$")
# Bütün kullanıcılar için aynı anda en fazla iki şartname işlenir (LLM servisini boğmamak için)
_ISLEM_SIRASI = threading.Semaphore(2)


GruplamaHatasi = IslemHatasi


def _madde_metni(m: Dict[str, Any], belge_adi: str) -> str:
    ust = " › ".join(x for x in (m["bolum"], m["baslik"]) if x)
    return f"[{belge_adi}] {m['no']} {ust}\n{m['metin']}"


class SartnameStore(IsMixin, KayitMixin, OcrMixin, TakipMixin, TeklifMixin, RiskMixin, DegisiklikMixin, SoruMixin):
    def __init__(self, klasor: Path, llm: Optional[EvrenLLMClient] = None) -> None:
        self.klasor = klasor
        self._llm = llm
        self._kilit = threading.RLock()
        self._calisan: set = set()
        self._isler: Dict[Tuple[str, str], str] = {}  # (şartname kimliği, iş) -> ilerleme yazısı
        self._gruplanan: Dict[str, str] = {}  # şartname kimliği -> ilerleme yazısı
        self._vektorler: Dict[str, np.ndarray] = {}
        self._http = httpx.Client(timeout=20.0)

    # ------------------------------------------------------------------ dosya
    def _yol(self, sid: str) -> Path:
        if not _KIMLIK.match(sid or ""):
            raise SartnameBulunamadi(sid)
        return self.klasor / sid

    def _oku(self, sid: str) -> Dict[str, Any]:
        with self._kilit:
            try:
                belge = json.loads((self._yol(sid) / "belge.json").read_text(encoding="utf-8"))
            except FileNotFoundError as exc:
                raise SartnameBulunamadi(sid) from exc
        # Gereksinim kimliği kayıttaki sırasıdır: listeye yalnızca sona eklenir, hiçbir kayıt silinmez
        for i, g in enumerate(belge["gereksinimler"], 1):
            g["id"] = f"r{i}"
        return belge

    def _yaz(self, belge: Dict[str, Any]) -> None:
        with self._kilit:
            hedef = self._yol(belge["id"]) / "belge.json"
            gecici = hedef.with_suffix(".tmp")
            gecici.write_text(json.dumps(belge, ensure_ascii=False), encoding="utf-8")
            os.replace(gecici, hedef)

    def _durum(self, belge: Dict[str, Any]) -> str:
        if belge["id"] in self._calisan:
            return "ISLENIYOR"
        tamam = belge["maddeler"] and len(belge["islenen"]) == len(belge["maddeler"]) and (self._yol(belge["id"]) / "vektor.npy").exists()
        return "HAZIR" if tamam else "YARIM"

    def _ozet(self, belge: Dict[str, Any]) -> Dict[str, Any]:
        return {
            **{k: belge[k] for k in ("id", "ad", "tur", "dosya", "yuklenme", "hata")},
            "tur_adi": TURLER[belge["tur"]], "durum": self._durum(belge),
            "madde_sayisi": len(belge["maddeler"]), "islenen_sayisi": len(belge["islenen"]),
            "gereksinim_sayisi": len(belge["gereksinimler"]), "ocr": bool(belge.get("ocr")),
            "ilerleme": self._isler.get((belge["id"], "ocr"), ""),
        }

    # ------------------------------------------------------------------ işlemler
    def _belgeler(self) -> List[Dict[str, Any]]:
        if not self.klasor.is_dir():
            return []
        belgeler = []
        for d in self.klasor.iterdir():
            if _KIMLIK.match(d.name):
                try:
                    belgeler.append(self._oku(d.name))
                except (SartnameBulunamadi, json.JSONDecodeError):
                    logger.warning("Şartname kaydı okunamadı: %s", d)
        return sorted(belgeler, key=lambda b: b["yuklenme"], reverse=True)

    # Kayıt ve "sürüyor" bilgisi aynı kilit altında okunur; yoksa işlem tam biterken eski kayıt "bitti" görünür
    def listele(self) -> List[Dict[str, Any]]:
        with self._kilit:
            return [self._ozet(b) for b in self._belgeler()]

    def getir(self, sid: str) -> Dict[str, Any]:
        with self._kilit:
            return self._getir(sid)

    def _getir(self, sid: str) -> Dict[str, Any]:
        belge = self._oku(sid)
        sira = {m["id"]: i for i, m in enumerate(belge["maddeler"])}
        belge["gereksinimler"].sort(key=lambda g: sira[g["madde_id"]])
        return {**self._ozet(belge), "maddeler": belge["maddeler"], "gereksinimler": belge["gereksinimler"],
                "ayrim_uyarisi": ayrim_uyarisi(belge["maddeler"]), "takip": belge.get("takip") or {}, "teklif_sayisi": self._klasor_sayisi(sid, "teklifler"),
                "degisiklik_sayisi": self._klasor_sayisi(sid, "degisiklikler"), "onceki_surum": belge.get("onceki_surum"),
                "risk_sayisi": sum(not b["kapali"] for b in self._risk_oku(sid)["bulgular"]),
                "gruplama": {"gruplar": [], "atama": {}, "hata": "", **(belge.get("gruplama") or {}),
                             "ilerleme": self._gruplanan.get(sid, "")}}

    def _yer_var_mi(self) -> None:
        if self.klasor.is_dir() and sum(1 for _ in self.klasor.iterdir()) >= MAX_SARTNAME:
            raise SartnameOkunamadi(f"En fazla {MAX_SARTNAME} şartname saklanabilir. Kullanmadıklarınızı silin.")

    def _klasor_sayisi(self, sid: str, ad: str) -> int:
        klasor = self._yol(sid) / ad
        return sum(1 for _ in klasor.iterdir()) if klasor.is_dir() else 0

    @staticmethod
    def _embed(metinler: List[str]) -> np.ndarray:
        return embed_texts(metinler)

    def yukle(self, dosya_adi: str, icerik: bytes, tur: str = "") -> Dict[str, Any]:
        dosya_adi = re.split(r"[\\/]", dosya_adi)[-1].strip()[:200]
        uzanti = Path(dosya_adi).suffix.lower()
        if uzanti not in DESTEKLENEN_UZANTILAR:
            raise SartnameOkunamadi("Yalnızca PDF, Word (.docx) ve metin (.txt) dosyaları yüklenebilir.")
        if tur and tur not in TURLER:
            raise SartnameOkunamadi("Şartname türü geçersiz.")
        self._yer_var_mi()
        sid = uuid.uuid4().hex[:12]
        d = self._yol(sid)
        d.mkdir(parents=True)
        try:
            kaynak = d / f"kaynak{uzanti}"
            kaynak.write_bytes(icerik)
            # Taranmış sayfa varsa belge arka planda OCR ile okunur; maddeler o zaman oluşur
            ocr = bool(self._ocr_sayfalari(kaynak))
            satirlar = [] if ocr else satirlari_oku(kaynak)
            belge = {
                "id": sid, "ad": Path(dosya_adi).stem, "dosya": dosya_adi, "tur": tur or tur_tahmin(dosya_adi, satirlar),
                "yuklenme": datetime.now().isoformat(timespec="seconds"), "hata": "",
                "maddeler": maddelere_ayir(satirlar), "islenen": [], "gereksinimler": [], "ocr": ocr, "tur_secildi": bool(tur),
            }
            self._yaz(belge)
        except BaseException:
            shutil.rmtree(d, ignore_errors=True)
            raise
        self.islemeyi_baslat(sid)
        return self._ozet(self._oku(sid))

    def sil(self, sid: str) -> None:
        with self._kilit:
            self._oku(sid)
            shutil.rmtree(self._yol(sid))
            self._vektorler.pop(sid, None)

    # ------------------------------------------------------------------ arka plan
    def islemeyi_baslat(self, sid: str) -> None:
        with self._kilit:
            self._oku(sid)
            if sid in self._calisan:
                return
            self._calisan.add(sid)
        threading.Thread(target=self._isle, args=(sid,), daemon=True, name=f"sartname-{sid}").start()

    def _isle(self, sid: str) -> None:
        hata = ""
        try:
            with _ISLEM_SIRASI:
                with self._kilit:
                    belge = self._oku(sid)
                    belge["hata"] = ""
                    self._yaz(belge)
                if not belge["maddeler"]:
                    belge = self._taranmisi_oku(sid)
                try:
                    self._vektorleri_hazirla(belge)
                except (httpx.HTTPError, RuntimeError, KeyError) as exc:
                    logger.warning("Şartname vektörleri üretilemedi (%s): %s", sid, exc)
                    hata = "Arama dizini hazırlanamadı."
                if self._gereksinimleri_cikar(belge):
                    hata = (hata + " Bazı maddelerin gereksinimleri çıkarılamadı.").strip()
        except SartnameBulunamadi:
            pass  # işlenirken silindi
        except IslemHatasi as exc:
            hata = str(exc)
        except Exception:  # noqa: BLE001 - iş parçacığı sessizce ölmesin
            logger.exception("Şartname işlenemedi: %s", sid)
            hata = "İşlem yarıda kaldı."
        finally:
            with self._kilit:
                self._calisan.discard(sid)
                self._isler.pop((sid, "ocr"), None)
                if hata:
                    if "Devam et" not in hata:
                        hata += " \"Devam et\" ile tamamlayabilirsiniz."
                    try:
                        self._yaz({**self._oku(sid), "hata": hata})
                    except (SartnameBulunamadi, OSError):
                        pass

    def _taranmisi_oku(self, sid: str) -> Dict[str, Any]:
        """Taranmış belgeyi OCR ile okuyup maddelerini kaydeder; güncel kaydı döndürür."""
        def ilerle(metin: str) -> None:
            with self._kilit:
                self._isler[(sid, "ocr")] = metin

        satirlar = self._satirlari_coz(next(self._yol(sid).glob("kaynak.*")), ilerle)
        with self._kilit:
            belge = self._oku(sid)
            belge["maddeler"] = maddelere_ayir(satirlar)
            if not belge.get("tur_secildi"):
                belge["tur"] = tur_tahmin(belge["dosya"], satirlar)
            self._yaz(belge)
            self._isler.pop((sid, "ocr"), None)
        return belge

    def kaynak_dosya(self, sid: str) -> Tuple[Path, str]:
        """Yüklenen dosyanın yolu ve özgün adı."""
        belge = self._oku(sid)
        yol = next(self._yol(sid).glob("kaynak.*"))
        return yol, belge["dosya"] if Path(belge["dosya"]).suffix.lower() == yol.suffix else belge["ad"] + yol.suffix

    def _vektorleri_hazirla(self, belge: Dict[str, Any]) -> None:
        yol = self._yol(belge["id"]) / "vektor.npy"
        if yol.exists():
            return
        matris = embed_texts([_madde_metni(m, belge["ad"])[:6000] for m in belge["maddeler"]])
        with self._kilit:
            self._oku(belge["id"])  # bu arada silindiyse yazma
            np.save(yol, matris)

    def _gereksinimleri_cikar(self, belge: Dict[str, Any]) -> int:
        """Henüz işlenmemiş maddeleri işler; başarısız grup sayısını döndürür."""
        islenen = set(belge["islenen"])
        kalan = iter(gruplara_bol([m for m in belge["maddeler"] if m["id"] not in islenen]))
        llm = self._llm or EvrenLLMClient()
        hatalar: List[str] = []
        silindi = threading.Event()

        def calis() -> None:
            while not silindi.is_set():
                with self._kilit:
                    grup = next(kalan, None)
                if grup is None:
                    return
                try:
                    bulunan = hiz_sinirina_uy(lambda: gereksinim_cikar(llm, belge["ad"], TURLER[belge["tur"]], grup))  # noqa: B023
                except Exception as exc:  # noqa: BLE001 - bir grubun hatası diğerlerini durdurmaz
                    logger.warning("Gereksinim çıkarılamadı (%s, %s): %s", belge["id"], grup[0]["id"], exc)
                    hatalar.append(grup[0]["id"])
                    continue
                try:
                    with self._kilit:
                        guncel = self._oku(belge["id"])
                        guncel["gereksinimler"].extend(bulunan)
                        guncel["islenen"].extend(m["id"] for m in grup)
                        self._yaz(guncel)
                except SartnameBulunamadi:
                    silindi.set()

        isciler = [threading.Thread(target=calis, daemon=True) for _ in range(PARALEL_GRUP)]
        for t in isciler:
            t.start()
        for t in isciler:
            t.join()
        if self._llm is None:
            llm.close()
        return len(hatalar)

    # ------------------------------------------------------------------ alt sistemler
    def gruplamayi_baslat(self, sid: str, yonerge: str = "") -> None:
        """Alt sistemlere bölmeyi arka planda başlatır. Önceki gruplama, yenisi hazır olana kadar korunur."""
        with self._kilit:
            if not self._oku(sid)["maddeler"]:
                raise IslemHatasi("Şartname henüz okunuyor; bitince bölebilirsiniz.")
            if sid in self._gruplanan:
                return
            self._gruplanan[sid] = "Alt sistemler belirleniyor"
        threading.Thread(target=self._grupla, args=(sid, yonerge), daemon=True, name=f"gruplama-{sid}").start()

    def _grupla(self, sid: str, yonerge: str) -> None:
        hata, sonuc = "", None
        llm = self._llm or EvrenLLMClient()
        try:
            belge = self._oku(sid)
            maddeler = belge["maddeler"]
            gruplar = hiz_sinirina_uy(lambda: alt_sistemleri_belirle(llm, belge["ad"], maddeler, yonerge))
            if not gruplar:
                hata = "Şartnamede ayrı alt sistem bulunamadı. Nasıl bölünmesini istediğinizi yazıp yeniden deneyin."
            else:
                atama = self._maddeleri_dagit(sid, llm, gruplar, maddeler)
                if atama:
                    # Karşılığı olmayan alt sistem gösterilmez; atanamayan madde kaybolmaz, işaretlenir
                    dolu = {a["grup"] for a in atama.values()}
                    kalan = {g["id"] for g in gruplar if g["id"] in dolu}
                    sonuc = {
                        "gruplar": [g for g in gruplar if g["id"] in kalan]
                        + [{"id": GENEL, "ad": GENEL_AD, "aciklama": "Bütün alt sistemleri bağlayan maddeler.", "uzmanlik": "", "yuklenici": ""}],
                        "atama": {m["id"]: {**a, "ilgili": [g for g in a["ilgili"] if g in kalan], "belirsiz": False}
                                  if (a := atama.get(m["id"])) else {"grup": GENEL, "ilgili": [], "belirsiz": True}
                                  for m in maddeler},
                        "yonerge": yonerge, "hata": "",
                    }
                else:
                    hata = "Maddeler alt sistemlere dağıtılamadı. Biraz sonra yeniden deneyin."
        except SartnameBulunamadi:
            pass
        except Exception as exc:  # noqa: BLE001 - iş parçacığı sessizce ölmesin
            logger.warning("Şartname gruplanamadı (%s): %s", sid, exc)
            hata = "Alt sistemler belirlenemedi. Yapay zekâ servisi yanıt vermemiş olabilir; biraz sonra yeniden deneyin."
        finally:
            if self._llm is None:
                llm.close()
            with self._kilit:
                self._gruplanan.pop(sid, None)
                try:
                    belge = self._oku(sid)
                    belge["gruplama"] = sonuc or {"gruplar": [], "atama": {}, **(belge.get("gruplama") or {}), "hata": hata}
                    self._yaz(belge)
                except (SartnameBulunamadi, OSError):
                    pass

    def _maddeleri_dagit(self, sid: str, llm: EvrenLLMClient, gruplar: List[Dict[str, Any]], maddeler: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
        paketler = iter(atama_paketleri(maddeler))
        atama: Dict[str, Dict[str, Any]] = {}
        islenen = [0]
        self._gruplanan[sid] = f"Maddeler dağıtılıyor · 0/{len(maddeler)}"

        def calis() -> None:
            while True:
                with self._kilit:
                    paket = next(paketler, None)
                if paket is None or not self._yol(sid).exists():
                    return
                try:
                    bulunan = hiz_sinirina_uy(lambda: maddeleri_ata(llm, gruplar, paket))  # noqa: B023
                    eksik = [m for m in paket if m["id"] not in bulunan]
                    if eksik:  # modelin atladığı maddeler bir kez daha sorulur
                        bulunan.update(hiz_sinirina_uy(lambda: maddeleri_ata(llm, gruplar, eksik)))  # noqa: B023
                except Exception as exc:  # noqa: BLE001 - kalan paketler sürsün; bu maddeler "belirsiz" olur
                    logger.warning("Maddeler dağıtılamadı (%s, %s): %s", sid, paket[0]["id"], exc)
                    bulunan = {}
                with self._kilit:
                    atama.update(bulunan)
                    islenen[0] += len(paket)
                    self._gruplanan[sid] = f"Maddeler dağıtılıyor · {islenen[0]}/{len(maddeler)}"

        isciler = [threading.Thread(target=calis, daemon=True) for _ in range(PARALEL_GRUP)]
        for t in isciler:
            t.start()
        for t in isciler:
            t.join()
        return atama

    def _gruplamayi_degistir(self, sid: str, islem: Callable[[Dict[str, Any]], None]) -> None:
        with self._kilit:
            belge = self._oku(sid)
            if sid in self._gruplanan:
                raise GruplamaHatasi("Alt sistemlere bölme sürüyor; bitince düzenleyebilirsiniz.")
            if not (belge.get("gruplama") or {}).get("gruplar"):
                raise GruplamaHatasi("Bu şartname henüz alt sistemlere bölünmedi.")
            islem(belge["gruplama"])
            self._yaz(belge)

    @staticmethod
    def _grup_bul(g: Dict[str, Any], gid: str) -> Dict[str, Any]:
        for grup in g["gruplar"]:
            if grup["id"] == gid:
                return grup
        raise GruplamaHatasi("Alt sistem bulunamadı; silinmiş olabilir.")

    def grup_kaydet(self, sid: str, gid: str, ad: str, aciklama: str, yuklenici: str) -> None:
        """Alt sistemi günceller; gid boşsa yeni alt sistem ekler."""
        ad = " ".join(ad.split())

        def islem(g: Dict[str, Any]) -> None:
            if not ad:
                raise GruplamaHatasi("Alt sistemin adı boş olamaz.")
            if any(x["id"] != gid and tr_lower(x["ad"]) == tr_lower(ad) for x in g["gruplar"]):
                raise GruplamaHatasi("Bu adda bir alt sistem zaten var.")
            if gid:
                self._grup_bul(g, gid).update(ad=ad, aciklama=aciklama.strip(), yuklenici=yuklenici.strip())
                return
            if len(g["gruplar"]) > MAX_GRUP:
                raise GruplamaHatasi(f"En fazla {MAX_GRUP} alt sistem oluşturulabilir.")
            yeni = f"g{max((int(x['id'][1:]) for x in g['gruplar'] if x['id'] != GENEL), default=0) + 1}"
            g["gruplar"].insert(len(g["gruplar"]) - 1, {"id": yeni, "ad": ad, "aciklama": aciklama.strip(), "uzmanlik": "", "yuklenici": yuklenici.strip()})

        self._gruplamayi_degistir(sid, islem)

    def grup_birlestir(self, sid: str, gid: str, hedef: str) -> None:
        """Alt sistemi kaldırır; maddeleri hedef alt sisteme geçer."""
        def islem(g: Dict[str, Any]) -> None:
            if gid == GENEL or gid == hedef:
                raise GruplamaHatasi("Bu alt sistem kaldırılamaz.")
            grup = self._grup_bul(g, gid)
            self._grup_bul(g, hedef)
            for a in g["atama"].values():
                if a["grup"] == gid:
                    a["grup"] = hedef
                ilgili = [hedef if x == gid else x for x in a["ilgili"]]
                a["ilgili"] = [x for x in dict.fromkeys(ilgili) if x not in (a["grup"], GENEL)]
            g["gruplar"].remove(grup)

        self._gruplamayi_degistir(sid, islem)

    def madde_tasi(self, sid: str, madde_idler: List[str], hedef: str) -> None:
        def islem(g: Dict[str, Any]) -> None:
            self._grup_bul(g, hedef)
            if not madde_idler or any(i not in g["atama"] for i in madde_idler):
                raise GruplamaHatasi("Taşınacak madde bulunamadı.")
            for i in madde_idler:
                a = g["atama"][i]
                a.update(grup=hedef, belirsiz=False, ilgili=[] if hedef == GENEL else [x for x in a["ilgili"] if x != hedef])

        self._gruplamayi_degistir(sid, islem)

    # ------------------------------------------------------------------ arama
    def _vektor(self, sid: str) -> Optional[np.ndarray]:
        with self._kilit:
            if sid not in self._vektorler:
                yol = self._yol(sid) / "vektor.npy"
                if not yol.exists():
                    return None
                self._vektorler[sid] = np.load(yol)
            return self._vektorler[sid]

    def ara(self, sorgu: str, sid: Optional[str] = None, adet: int = 10) -> Dict[str, Any]:
        """
        Kelime ve anlam aramasını birleştirir, sonucu yeniden sıralama modeliyle düzenler. Yapay zekâ
        servisi yanıt vermezse yalnızca kelime aramasıyla sonuç döner (`anlamsal: False`).
        """
        sorgu = sorgu.strip()
        belgeler = [self._oku(sid)] if sid else self._belgeler()
        kayitlar: List[Tuple[Dict[str, Any], Dict[str, Any]]] = [(b, m) for b in belgeler for m in b["maddeler"]]
        if not sorgu or not kayitlar:
            return {"sonuclar": [], "anlamsal": True}

        no = re.fullmatch(r"(?:madde\s*)?(\d+(?:\.\d+)*)\.?", tr_lower(sorgu))
        if no:  # madde numarasıyla arama: numara ve alt maddeleri
            n = no.group(1)
            secilen = [i for i, (_, m) in enumerate(kayitlar) if m["no"] == n or m["no"].startswith(n + ".")]
            if secilen:
                return {"sonuclar": [self._sonuc(*kayitlar[i]) for i in secilen[:30]], "anlamsal": True}

        nolar = [m["no"] for _, m in kayitlar]
        if kodlu := kod_uyanlar(sorgu, nolar):  # tireli kod: "603 b1", "603b1", "madde 603"
            return {"sonuclar": [self._sonuc(*kayitlar[i]) for i in kodlu[:30]], "anlamsal": True}
        anilan = cumledeki_kodlar(sorgu, nolar)  # sorguda adı geçen maddeler sonuçların başına gelir

        kelime = self._kelime_sirasi(sorgu, kayitlar)
        anlam: List[int] = []
        anlamsal = True
        try:
            anlam = self._anlam_sirasi(sorgu, belgeler)
        except (httpx.HTTPError, RuntimeError, KeyError) as exc:
            logger.warning("Şartname aramasında vektör kullanılamadı: %s", exc)
            anlamsal = False
        # Karşılıklı sıra birleştirmesi (RRF)
        puan: Dict[int, float] = {}
        for liste in (kelime[:ARAMA_ADAY], anlam[:ARAMA_ADAY]):
            for sira, i in enumerate(liste):
                puan[i] = puan.get(i, 0.0) + 1.0 / (30 + sira)
        adaylar = sorted(puan, key=lambda i: -puan[i])[:ARAMA_ADAY]
        if anlamsal and len(adaylar) > 1:
            try:
                adaylar = self._yeniden_sirala(sorgu, adaylar, kayitlar)
            except (httpx.HTTPError, ValueError, KeyError) as exc:
                logger.warning("Şartname araması yeniden sıralanamadı: %s", exc)
        adaylar = anilan + [i for i in adaylar if i not in anilan]
        return {"sonuclar": [self._sonuc(*kayitlar[i]) for i in adaylar[:adet]], "anlamsal": anlamsal}

    def _sonuc(self, belge: Dict[str, Any], m: Dict[str, Any]) -> Dict[str, Any]:
        return {
            **m, "sartname_id": belge["id"], "sartname_adi": belge["ad"], "tur_adi": TURLER[belge["tur"]],
            "gereksinimler": [g for g in belge["gereksinimler"] if g["madde_id"] == m["id"]],
        }

    @staticmethod
    def _kelime_sirasi(sorgu: str, kayitlar: List[Tuple[Dict[str, Any], Dict[str, Any]]]) -> List[int]:
        def kokler(metin: str) -> set:
            # Kısa ama ayırt edici terimler (RAM, SSD, KDV, 16) de sayılır
            return stems(metin) | set(re.findall(r"\b(?:[a-zçğıöşü]{2,3}|\d+)\b", tr_lower(metin)))

        q = kokler(sorgu) - {"ve", "ile", "bir", "bu", "ne", "mi", "mı", "de", "da", "en", "az", "çok", "var", "kaç"}
        govde = [kokler(f"{m['baslik']} {m['metin']}") for _, m in kayitlar]
        n = len(govde)
        agirlik = {t: math.log(1 + n / (1 + sum(t in g for g in govde))) for t in q}
        puan = [sum(agirlik[t] for t in q & g) / (1 + 0.1 * math.log(1 + len(g))) for g in govde]
        return sorted((i for i in range(n) if puan[i] > 0), key=lambda i: -puan[i])

    def _anlam_sirasi(self, sorgu: str, belgeler: List[Dict[str, Any]]) -> List[int]:
        satirlar: List[np.ndarray] = []
        konum: List[int] = []
        bas = 0
        for b in belgeler:
            v = self._vektor(b["id"])
            if v is not None and len(v) == len(b["maddeler"]):
                satirlar.append(v)
                konum.extend(range(bas, bas + len(v)))
            bas += len(b["maddeler"])
        if not satirlar:
            return []
        q = embed_texts([f"Instruct: Verilen ihtiyaç veya soruyla ilgili şartname maddelerini bul\nQuery: {sorgu}"],
                        client=self._http, max_retries=1)[0]
        return [konum[int(j)] for j in np.argsort(-(np.vstack(satirlar) @ q))]

    def _yeniden_sirala(self, sorgu: str, adaylar: List[int], kayitlar: List[Tuple[Dict[str, Any], Dict[str, Any]]]) -> List[int]:
        taban = os.getenv("EVREN_BASE_URL", "https://evren-llmapi.ssyz.org.tr/v1").rstrip("/")
        metinler = [f"{kayitlar[i][1]['no']} {kayitlar[i][1]['baslik']}: "
                    + relevant_excerpt(kayitlar[i][1]["metin"], sorgu, 2500) for i in adaylar]
        yanit = self._http.post(
            f"{taban}/rerank", headers={"Authorization": f"Bearer {os.getenv('EVREN_API_KEY', '')}"},
            json={"model": os.getenv("MODEL_RERANKER", "qwen3-reranker-8b"), "query": sorgu, "documents": metinler},
        )
        yanit.raise_for_status()
        veri = yanit.json()
        puan = {int(r["index"]): float(r.get("relevance_score", r.get("score", 0.0)))
                for r in veri.get("results") or veri.get("data") or []}
        if not puan:
            return adaylar
        return [adaylar[j] for j in sorted(range(len(adaylar)), key=lambda j: -puan.get(j, 0.0))]
