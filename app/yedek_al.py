"""
Kullanıcı verilerinin yedeği (app/yedek_al.py).

`data/app/` (hesaplar, oturumlar, model ayarları, günlükler) ve `data/users/` (projeler,
sohbetler, çıktılar, işlem geçmişi) ve `data/kutuphaneler/` (kütüphane tanımları, yüklenen
belgeler, işlenmiş sürümler) tarihli tek bir zip dosyasına yazılır. Silinen kütüphaneler
(`_silinenler/`) yedeğe alınmaz.

Kullanım (proje klasöründe, sanal ortam etkinken):
    python -m app.yedek_al                      # yedekler/mevzuat_yedek_YYYYAAGG_SSDDss.zip
    python -m app.yedek_al --hedef D:/yedekler  # başka klasöre
    python -m app.yedek_al --ciktisiz           # Word/PDF çıktıları (exports/) hariç
    python -m app.yedek_al --sakla 10           # en yeni 10 yedek kalsın, eskileri silinsin

`app.db` SQLite'ın kendi yedekleme işleviyle kopyalanır; sunucu açıkken alınan yedekte de
veritabanı tutarlıdır. Proje ve sohbet dosyaları yazılırken kopyalanmasın diye yedeği
mümkünse sunucu kapalıyken alın.

Geri yükleme: sunucuyu kapatın, zip'in içindeki `data/` klasörünü proje klasörüne açın
(var olan `data/app`, `data/users` ve `data/kutuphaneler` klasörlerinin üzerine).
"""

from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import tempfile
import zipfile
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

PROJECT_ROOT = Path(__file__).resolve().parents[1]
YEDEK_KLASORU = PROJECT_ROOT / "yedekler"
DOSYA_ONEKI = "mevzuat_yedek_"
BILGI_DOSYASI = "yedek_bilgisi.json"
_YEDEKLENEN = ("data/app", "data/users", "data/kutuphaneler")


def _sqlite_kopyala(kaynak: Path, hedef: Path) -> None:
    """Açık bir veritabanını da tutarlı kopyalar (sqlite3 backup API)."""
    src = sqlite3.connect(f"file:{kaynak.as_posix()}?mode=ro", uri=True, timeout=10)
    dst = sqlite3.connect(hedef)
    try:
        src.backup(dst)
    finally:
        dst.close()
        src.close()


def yedek_al(
    hedef_klasor: Path = YEDEK_KLASORU,
    kok: Path = PROJECT_ROOT,
    ciktisiz: bool = False,
    simdi: Optional[datetime] = None,
) -> Path:
    """Yedek zip'ini yazar ve yolunu döndürür."""
    simdi = simdi or datetime.now()
    hedef_klasor = Path(hedef_klasor)
    hedef_klasor.mkdir(parents=True, exist_ok=True)
    zip_yolu = hedef_klasor / f"{DOSYA_ONEKI}{simdi:%Y%m%d_%H%M%S}.zip"
    if zip_yolu.exists():
        raise FileExistsError(f"Aynı adla bir yedek zaten var: {zip_yolu}")
    gecici = zip_yolu.with_suffix(".zip.yaziliyor")
    try:
        _zip_yaz(gecici, kok, ciktisiz, simdi)
    except BaseException:
        gecici.unlink(missing_ok=True)
        raise
    gecici.replace(zip_yolu)
    return zip_yolu


def _zip_yaz(gecici: Path, kok: Path, ciktisiz: bool, simdi: datetime) -> None:
    dosya_sayisi = 0
    toplam_bayt = 0
    kullanicilar: List[str] = []
    with tempfile.TemporaryDirectory() as tmp, zipfile.ZipFile(gecici, "w", zipfile.ZIP_DEFLATED) as zf:
        for alt in _YEDEKLENEN:
            klasor = kok / alt
            if not klasor.is_dir():
                continue
            for yol in sorted(p for p in klasor.rglob("*") if p.is_file()):
                goreli = yol.relative_to(kok)
                parcalar = goreli.parts
                if "_silinenler" in parcalar:
                    continue
                if ciktisiz and "exports" in parcalar:
                    continue
                if yol.suffix in (".db-wal", ".db-shm", ".db-journal"):
                    continue  # SQLite yan dosyaları; veritabanı backup API ile tam kopyalanıyor
                if yol.suffix == ".db":
                    kopya = Path(tmp) / yol.name
                    _sqlite_kopyala(yol, kopya)
                    zf.write(kopya, goreli.as_posix())
                    toplam_bayt += kopya.stat().st_size
                else:
                    zf.write(yol, goreli.as_posix())
                    toplam_bayt += yol.stat().st_size
                dosya_sayisi += 1
        users = kok / "data" / "users"
        if users.is_dir():
            kullanicilar = sorted(p.name for p in users.iterdir() if p.is_dir())
        bilgi: Dict[str, object] = {
            "tarih": simdi.isoformat(timespec="seconds"),
            "klasorler": list(_YEDEKLENEN),
            "ciktilar_dahil": not ciktisiz,
            "dosya_sayisi": dosya_sayisi,
            "toplam_bayt": toplam_bayt,
            "kullanici_klasorleri": kullanicilar,
        }
        zf.writestr(BILGI_DOSYASI, json.dumps(bilgi, ensure_ascii=False, indent=2))


def dogrula(zip_yolu: Path) -> Dict[str, object]:
    """Zip'in bozuk olmadığını ve içindeki veritabanının açıldığını denetler."""
    with zipfile.ZipFile(zip_yolu) as zf:
        bozuk = zf.testzip()
        if bozuk:
            raise ValueError(f"Yedekte bozuk dosya: {bozuk}")
        bilgi = json.loads(zf.read(BILGI_DOSYASI).decode("utf-8"))
        for ad in zf.namelist():
            if ad.endswith(".db"):
                with tempfile.TemporaryDirectory() as tmp:
                    yol = Path(zf.extract(ad, tmp))
                    conn = sqlite3.connect(yol)
                    try:
                        sonuc = conn.execute("PRAGMA integrity_check").fetchone()[0]
                    finally:
                        conn.close()
                    if sonuc != "ok":
                        raise ValueError(f"{ad} bütünlük denetimi: {sonuc}")
    return bilgi


def eskileri_sil(hedef_klasor: Path, sakla: int) -> List[Path]:
    """En yeni `sakla` yedek dışındakileri siler; yalnızca bu betiğin adlandırdığı dosyalara dokunur."""
    yedekler = sorted(Path(hedef_klasor).glob(f"{DOSYA_ONEKI}*.zip"))
    silinecek = yedekler[:-sakla] if sakla > 0 else []
    for p in silinecek:
        p.unlink()
    return silinecek


def main(argv: Optional[List[str]] = None) -> int:
    parser = argparse.ArgumentParser(description="Mimir kullanıcı verisi yedeği")
    parser.add_argument("--hedef", type=Path, default=YEDEK_KLASORU, help="yedeğin yazılacağı klasör")
    parser.add_argument("--ciktisiz", action="store_true", help="Word/PDF çıktılarını (exports/) yedeğe alma")
    parser.add_argument("--sakla", type=int, default=0, help="en yeni N yedek kalsın (0: hiçbirini silme)")
    args = parser.parse_args(argv)

    zip_yolu = yedek_al(args.hedef, ciktisiz=args.ciktisiz)
    bilgi = dogrula(zip_yolu)
    boyut_mb = zip_yolu.stat().st_size / 1024 / 1024
    print(f"Yedek yazıldı: {zip_yolu}")
    print(f"  {bilgi['dosya_sayisi']} dosya, {len(bilgi['kullanici_klasorleri'])} kullanıcı klasörü, "
          f"{boyut_mb:.1f} MB (sıkıştırılmış). Doğrulama: tamam.")
    if args.sakla:
        for p in eskileri_sil(args.hedef, args.sakla):
            print(f"  Eski yedek silindi: {p.name}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
