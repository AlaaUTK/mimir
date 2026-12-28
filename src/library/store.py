"""
Kütüphane deposu: `data/kutuphaneler/<kimlik>/` klasörleri.

    kutuphane.json   tanım: ad, tanıtım yazısı, sahip, belgeler (dosya, seviye, kilit …), elle yazılmış bağlar
    ham/             yüklenen PDF / Word / metin dosyaları
    surumler/0001/   yayımlanan işleme sonucu: belge JSON'ları, atıf grafı, vektörler, not tabloları

Tanım istendiği kadar değiştirilebilir; arama ve denetim her zaman `yayin` alanındaki sürümü okur. Yeni
sürüm ayrı klasörde hazırlanır ve bitince tek adımda yayına alınır, işleme yarıda kalırsa eskisi çalışır.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from src.library import levels, tanima
from src.library.profil import TANITIM_SINIRI

PROJECT_ROOT = Path(__file__).resolve().parents[2]
KUTUPHANELER_DIR = PROJECT_ROOT / "data" / "kutuphaneler"
TANIM = "kutuphane.json"
KIMLIK_RE = re.compile(r"^[a-z0-9][a-z0-9_]{0,59}$")
UZANTILAR = {".pdf", ".docx", ".txt"}
KAPSAMLAR = {"tumu": "Bütün maddeler", "atif_alan": "İlk iki madde ve atıf alan maddeler", "secili": "Seçilen maddeler"}
AYRISTIRMALAR = {
    "otomatik": "Otomatik", "standard": "MADDE düzeni", "numbered_items": "Numaralı esaslar (1, 2, 3 …)",
    "bolumler": "Başlıklara göre bölümler", "not_tablosu": "Not dönüşüm tablosu",
}
# Ekrandan değiştirilebilen belge alanları
DUZENLENEBILIR = (
    "ad", "kisa_ad", "norm_turu", "norm_seviyesi", "degistirilemez", "yururluk_tarihi", "kaynak",
    "durum", "ayristirma", "kapsam", "secili_maddeler", "takma_adlar",
)
# İşleme sonucunu etkileyen tanım alanları (yayındaki sürümün güncel olup olmadığı bunlardan anlaşılır)
_ISLEME_ALANLARI = ("belgeler", "madde_baglari", "belge_ustleri", "kurum_adlari", "not_donusumu")


class KutuphaneHatasi(ValueError):
    """Kullanıcıya gösterilecek kütüphane hatası."""


class KutuphaneYok(KutuphaneHatasi):
    pass


def _simdi() -> str:
    return datetime.now().isoformat(timespec="seconds")


def tanim_ozeti(tanim: Dict[str, Any]) -> str:
    veri = {k: tanim.get(k) for k in _ISLEME_ALANLARI}
    return hashlib.sha1(json.dumps(veri, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


class KutuphaneDeposu:
    """Kütüphane tanımlarını okur ve yazar. İş parçacığı güvenlidir."""

    def __init__(self, kok: Optional[Path] = None) -> None:
        self.kok = Path(kok) if kok else KUTUPHANELER_DIR
        self._lock = threading.RLock()

    # -------------------------------------------------------------- yollar
    def klasor(self, kimlik: str) -> Path:
        if not KIMLIK_RE.fullmatch(str(kimlik or "")):
            raise KutuphaneYok("Kütüphane bulunamadı.")
        return self.kok / kimlik

    def ham(self, kimlik: str) -> Path:
        return self.klasor(kimlik) / "ham"

    def surum_klasoru(self, kimlik: str, surum: str) -> Path:
        return self.klasor(kimlik) / "surumler" / surum

    def yayin_klasoru(self, kimlik: str) -> Optional[Path]:
        yayin = self.oku(kimlik).get("yayin")
        return self.surum_klasoru(kimlik, yayin) if yayin else None

    # -------------------------------------------------------------- okuma / yazma
    def oku(self, kimlik: str) -> Dict[str, Any]:
        yol = self.klasor(kimlik) / TANIM
        with self._lock:
            if not yol.exists():
                raise KutuphaneYok("Kütüphane bulunamadı.")
            return json.loads(yol.read_text(encoding="utf-8"))

    def _yaz(self, tanim: Dict[str, Any]) -> None:
        yol = self.klasor(tanim["id"]) / TANIM
        tmp = yol.with_suffix(".tmp")
        tmp.write_text(json.dumps(tanim, ensure_ascii=False, indent=2), encoding="utf-8")
        os.replace(tmp, yol)

    def guncelle(self, kimlik: str, islem: Callable[[Dict[str, Any]], None]) -> Dict[str, Any]:
        """Tanımı kilit altında okur, `islem` ile değiştirir ve yazar."""
        with self._lock:
            tanim = self.oku(kimlik)
            islem(tanim)
            tanim["guncelleme"] = _simdi()
            self._yaz(tanim)
            return tanim

    def listele(self) -> List[Dict[str, Any]]:
        out = []
        if self.kok.exists():
            for yol in sorted(self.kok.glob(f"*/{TANIM}")):
                if KIMLIK_RE.fullmatch(yol.parent.name):
                    out.append(self.oku(yol.parent.name))
        out.sort(key=lambda t: (not t.get("varsayilan"), t.get("sahip") is not None, tanima.tr_lower(t["ad"])))
        return out

    # -------------------------------------------------------------- kütüphane
    def olustur(self, ad: str, kisa_ad: str = "", sahip: Optional[int] = None,
                kurum_adlari: Optional[List[str]] = None, kimlik: str = "") -> Dict[str, Any]:
        ad = " ".join((ad or "").split())[:160]
        if len(ad) < 2:
            raise KutuphaneHatasi("Kütüphane adı en az 2 karakter olmalı.")
        kisa_ad = " ".join((kisa_ad or "").split())[:40] or ad[:40]
        with self._lock:
            self.kok.mkdir(parents=True, exist_ok=True)
            dolu = [p.name for p in self.kok.iterdir() if p.is_dir()]
            kimlik = kimlik or tanima.benzersiz(tanima.slug(kisa_ad, 40), dolu)
            if kimlik in dolu:
                raise KutuphaneHatasi("Bu kimlikte bir kütüphane zaten var.")
            tanim = {
                "id": kimlik, "ad": ad, "kisa_ad": kisa_ad, "sahip": sahip, "varsayilan": False,
                "kurum_adlari": list(dict.fromkeys(k for k in (kurum_adlari or [ad, kisa_ad]) if k)),
                "olusturma": _simdi(), "guncelleme": _simdi(),
                "yayin": None, "yayin_ozeti": None, "son_islem": None,
                "tanitim": "", "belgeler": [], "madde_baglari": [], "belge_ustleri": {}, "not_donusumu": {},
            }
            (self.klasor(kimlik) / "ham").mkdir(parents=True)
            self._yaz(tanim)
        return tanim

    def sil(self, kimlik: str) -> None:
        """Kütüphaneyi listeden kaldırır; klasörü `_silinenler/` altına taşınır, dosyalar yok edilmez."""
        with self._lock:
            tanim = self.oku(kimlik)
            if tanim.get("varsayilan"):
                raise KutuphaneHatasi("Ana kütüphane silinemez. Önce başka bir kütüphaneyi ana kütüphane yapın.")
            cop = self.kok / "_silinenler"
            cop.mkdir(exist_ok=True)
            shutil.move(str(self.klasor(kimlik)), str(cop / f"{kimlik}_{datetime.now():%Y%m%d_%H%M%S_%f}"))

    def varsayilan_yap(self, kimlik: str) -> None:
        with self._lock:
            hedef = self.oku(kimlik)
            if hedef.get("sahip") is not None:
                raise KutuphaneHatasi("Yalnızca ortak kütüphaneler ana kütüphane olabilir.")
            if not hedef.get("yayin"):
                raise KutuphaneHatasi("Kütüphane henüz işlenmedi; ana kütüphane yapılamaz.")
            for t in self.listele():
                if bool(t.get("varsayilan")) != (t["id"] == kimlik):
                    self.guncelle(t["id"], lambda x, v=t["id"] == kimlik: x.update(varsayilan=v))

    def varsayilan_kimlik(self) -> str:
        """Ortam değişkeni (testler) → ana kütüphane → işlenmiş ilk ortak kütüphane."""
        ortam = os.getenv("VARSAYILAN_KUTUPHANE", "").strip()
        if ortam:
            return ortam
        hazir = [t for t in self.listele() if t.get("yayin") and t.get("sahip") is None]
        if not hazir:
            raise KutuphaneYok("İşlenmiş ortak kütüphane yok.")
        return next((t["id"] for t in hazir if t.get("varsayilan")), hazir[0]["id"])

    # -------------------------------------------------------------- belgeler
    def belge_ekle(self, kimlik: str, dosya_adi: str, icerik: bytes, ek: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        """Dosyayı `ham/` klasörüne yazar ve önerilen bilgilerle belge kaydı açar."""
        from src.ingestion.auto_parser import satirlari_onar
        from src.ingestion.document_parser import read_raw_document

        ad = re.sub(r"[\x00-\x1f<>:\"/\\|?*]+", " ", Path(dosya_adi.replace("\\", "/")).name).strip(" .")
        uzanti = Path(ad).suffix.lower()
        if uzanti not in UZANTILAR:
            raise KutuphaneHatasi("Yalnızca PDF, Word (.docx) ve metin (.txt) dosyaları eklenebilir.")
        if (uzanti == ".pdf" and b"%PDF" not in icerik[:1024]) or (uzanti == ".docx" and icerik[:2] != b"PK"):
            raise KutuphaneHatasi("Dosya bozuk ya da uzantısı içeriğiyle uyuşmuyor.")
        ozet = hashlib.sha256(icerik).hexdigest()
        ad = Path(ad).stem[:140].strip() + uzanti
        with self._lock:
            tanim = self.oku(kimlik)
            ayni = next((b for b in tanim["belgeler"] if b.get("sha256") == ozet), None)
            if ayni:
                raise KutuphaneHatasi(f"Bu dosya kütüphanede zaten var: {ayni['ad']}")
            klasor = self.ham(kimlik)
            klasor.mkdir(parents=True, exist_ok=True)
            hedef, n = klasor / ad, 2
            while hedef.exists():
                hedef, n = klasor / f"{Path(ad).stem} ({n}){uzanti}", n + 1
            hedef.write_bytes(icerik)
            try:
                satirlar = satirlari_onar(read_raw_document(hedef))
                if sum(len(s) for s in satirlar) < 40:
                    raise KutuphaneHatasi("Dosyada okunabilir metin yok (taranmış görüntü olabilir).")
                belge = self._belge_kaydi(tanim, hedef.name, satirlar, ek or {})
            except KutuphaneHatasi:
                hedef.unlink()
                raise
            except Exception as exc:
                hedef.unlink()
                raise KutuphaneHatasi("Dosya okunamadı; bozuk ya da şifreli olabilir.") from exc
            belge["sha256"] = ozet
            self.guncelle(kimlik, lambda t: t["belgeler"].append(belge))
        return belge

    @staticmethod
    def _belge_kaydi(tanim: Dict[str, Any], dosya: str, satirlar: List[str], ek: Dict[str, Any]) -> Dict[str, Any]:
        belge = {**tanima.belge_oner(dosya, satirlar, tanim.get("kurum_adlari") or []), **ek}
        if "ad" in ek and "kisa_ad" not in ek:
            belge["kisa_ad"] = tanima.kisa_ad(belge["ad"], tanim.get("kurum_adlari") or [])
        kok = f"kanun_{no}" if (no := tanima.kanun_no(belge["ad"])) else tanima.slug(tanima.kisa_ad(belge["ad"], tanim.get("kurum_adlari") or []))
        kok = tanima.benzersiz(ek.get("belge_id") or kok, [b["belge_id"] for b in tanim["belgeler"]])
        return {
            "belge_id": kok, "madde_prefix": kok, "dosya": dosya,
            **{k: v for k, v in belge.items() if k not in ("belge_id", "madde_prefix", "dosya")},
            "kaynak": belge.get("kaynak", ""), "durum": belge.get("durum", "yururlukte"),
            "ayristirma": belge.get("ayristirma", "otomatik"), "kapsam": belge.get("kapsam", "tumu"),
            "secili_maddeler": belge.get("secili_maddeler", ""), "takma_adlar": belge.get("takma_adlar", []),
        }

    def belge_sil(self, kimlik: str, belge_id: str) -> None:
        with self._lock:
            belge = next((b for b in self.oku(kimlik)["belgeler"] if b["belge_id"] == belge_id), None)
            if belge is None:
                raise KutuphaneYok("Belge bulunamadı.")
            self.guncelle(kimlik, lambda t: t.update(belgeler=[b for b in t["belgeler"] if b["belge_id"] != belge_id]))
            (self.ham(kimlik) / belge["dosya"]).unlink(missing_ok=True)

    def tanim_kaydet(self, kimlik: str, ad: str, kisa_ad: str, belgeler: List[Dict[str, Any]],
                     kurum_adlari: Optional[List[str]] = None, tanitim: Optional[str] = None) -> Dict[str, Any]:
        """Kütüphane adını, tanıtım yazısını ve belge özelliklerini (seviye, kilit, kapsam …) yazar."""
        temiz = {str(b.get("belge_id")): _belge_dogrula(b) for b in belgeler}

        def _uygula(t: Dict[str, Any]) -> None:
            if len((ad or "").strip()) < 2:
                raise KutuphaneHatasi("Kütüphane adı en az 2 karakter olmalı.")
            t["ad"] = " ".join(ad.split())[:160]
            t["kisa_ad"] = " ".join((kisa_ad or ad).split())[:40]
            if tanitim is not None:
                t["tanitim"] = tanitim.strip()[:TANITIM_SINIRI]
            if kurum_adlari is not None:
                t["kurum_adlari"] = [" ".join(k.split())[:160] for k in kurum_adlari if k.strip()][:10]
            for b in t["belgeler"]:
                b.update(temiz.get(b["belge_id"], {}))

        return self.guncelle(kimlik, _uygula)


def _belge_dogrula(b: Dict[str, Any]) -> Dict[str, Any]:
    out = {k: b[k] for k in DUZENLENEBILIR if k in b}
    etiket = str(b.get("ad") or b.get("belge_id") or "Belge")
    if "ad" in out:
        out["ad"] = " ".join(str(out["ad"]).split())[:400]
        if len(out["ad"]) < 3:
            raise KutuphaneHatasi("Belge adı en az 3 karakter olmalı.")
    if "kisa_ad" in out:
        out["kisa_ad"] = " ".join(str(out["kisa_ad"]).split())[:90] or out.get("ad", "")[:70]
    if "norm_seviyesi" in out:
        try:
            out["norm_seviyesi"] = int(out["norm_seviyesi"])
        except (TypeError, ValueError):
            out["norm_seviyesi"] = 0
        if out["norm_seviyesi"] not in levels.SEVIYELER:
            raise KutuphaneHatasi(f"{etiket}: geçersiz norm seviyesi.")
    if "degistirilemez" in out:
        out["degistirilemez"] = bool(out["degistirilemez"])
    if "yururluk_tarihi" in out:
        tarih = str(out["yururluk_tarihi"] or "").strip()
        try:
            out["yururluk_tarihi"] = datetime.strptime(tarih, "%Y-%m-%d").date().isoformat() if tarih else None
        except ValueError as exc:
            raise KutuphaneHatasi(f"{etiket}: yürürlük tarihi geçersiz.") from exc
    if out.get("durum", "yururlukte") not in ("yururlukte", "mulga"):
        raise KutuphaneHatasi(f"{etiket}: geçersiz durum.")
    if out.get("kapsam", "tumu") not in KAPSAMLAR:
        raise KutuphaneHatasi(f"{etiket}: geçersiz madde kapsamı.")
    if out.get("kapsam") == "secili" and not madde_secimi(str(out.get("secili_maddeler") or "")):
        raise KutuphaneHatasi(f"{etiket}: alınacak madde numaralarını yazın (örn. 1-5, 12, geçici 3).")
    if "ayristirma" in out and not re.fullmatch(r"[a-z_]{3,30}", str(out["ayristirma"])):
        raise KutuphaneHatasi(f"{etiket}: geçersiz ayrıştırma biçimi.")
    if "takma_adlar" in out:
        out["takma_adlar"] = [" ".join(str(a).split())[:200] for a in out["takma_adlar"] or [] if str(a).strip()][:10]
    for alan in ("norm_turu", "kaynak", "secili_maddeler"):
        if alan in out:
            out[alan] = str(out[alan] or "").strip()[:500]
    return out


def madde_secimi(metin: str) -> set:
    """'1-5, 12, 53/A, geçici 3, ek 1' -> {'m1', …, 'm12', 'm53a', 'gm3', 'em1'}"""
    out = set()
    for parca in re.split(r"[,;]+", tanima.tr_lower(metin)):
        parca = parca.strip().rstrip(".")
        m = re.fullmatch(r"(geçici|ek)?\s*(?:m\.|madde)?\s*(\d{1,4})\s*(?:/\s*([a-zçğıöşü]))?(?:\s*[-–]\s*(\d{1,4}))?", parca)
        if not m:
            continue
        on = {"geçici": "gm", "ek": "em"}.get(m.group(1) or "", "m")
        if m.group(4):
            out |= {f"{on}{n}" for n in range(int(m.group(2)), min(int(m.group(4)), int(m.group(2)) + 2000) + 1)}
        else:
            harf = {"ç": "ch", "ğ": "gh", "ö": "oh", "ş": "sh", "ü": "uh"}.get(m.group(3) or "", m.group(3) or "")
            out.add(f"{on}{m.group(2)}{harf}")
    return out
