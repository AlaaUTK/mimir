"""
Yedekleme betiği testi (tests/test_yedekleme.py). LLM ve sunucu gerekmez.

Geçici bir klasörde sahte `data/app` (açık bağlantılı SQLite dahil) ve `data/users` kurulur;
`app.yedek_al` ile yedek alınır ve içerik, doğrulama, --ciktisiz ve --sakla davranışı sınanır.
Gerçek kullanıcı verisine dokunulmaz.
"""

from __future__ import annotations

import json
import sqlite3
import sys
import tempfile
import zipfile
from datetime import datetime, timedelta
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.yedek_al import BILGI_DOSYASI, dogrula, eskileri_sil, yedek_al  # noqa: E402


def main() -> None:
    gecen, toplam = 0, 0

    def check(ad: str, kosul: bool, ayrinti: str = "") -> None:
        nonlocal gecen, toplam
        toplam += 1
        gecen += bool(kosul)
        print(f"  [{'OK' if kosul else 'HATA'}] {ad}" + (f" ({ayrinti})" if ayrinti and not kosul else ""))

    print("=" * 72)
    print("YEDEKLEME TESTİ")
    print("=" * 72)
    with tempfile.TemporaryDirectory() as tmp:
        kok = Path(tmp) / "kok"
        (kok / "data/app/logs").mkdir(parents=True)
        (kok / "data/app/logs/sunucu.log").write_text("günlük", encoding="utf-8")
        (kok / "data/app/model_ayarlari.json").write_text("{}", encoding="utf-8")
        p = kok / "data/users/7/projects/P-0001"
        p.mkdir(parents=True)
        (p / "proje.json").write_text(json.dumps({"ad": "Deneme"}), encoding="utf-8")
        (kok / "data/users/7/exports").mkdir(parents=True)
        (kok / "data/users/7/exports/cikti.docx").write_bytes(b"docx")
        for k in ("ozel", "_silinenler/eski"):
            (kok / "data/kutuphaneler" / k).mkdir(parents=True)
            (kok / "data/kutuphaneler" / k / "kutuphane.json").write_text("{}", encoding="utf-8")

        # Sunucu açıkmış gibi: bağlantı açık, son yazma commit'li
        db = sqlite3.connect(kok / "data/app/app.db")
        db.execute("PRAGMA journal_mode=WAL")
        db.execute("CREATE TABLE users (email TEXT)")
        db.execute("INSERT INTO users VALUES ('a@metu.edu.tr')")
        db.commit()

        hedef = Path(tmp) / "yedekler"
        t0 = datetime(2026, 12, 16, 12, 0, 0)
        z1 = yedek_al(hedef, kok=kok, simdi=t0)
        check("zip yazıldı ve adı tarihli", z1.name == "mevzuat_yedek_20261216_120000.zip")
        with zipfile.ZipFile(z1) as zf:
            adlar = set(zf.namelist())
            bilgi = json.loads(zf.read(BILGI_DOSYASI))
        check("proje dosyası yedekte", "data/users/7/projects/P-0001/proje.json" in adlar)
        check("model ayarları ve günlük yedekte",
              {"data/app/model_ayarlari.json", "data/app/logs/sunucu.log"} <= adlar)
        check("Word/PDF çıktısı yedekte", "data/users/7/exports/cikti.docx" in adlar)
        check("kütüphane yedekte, silinen kütüphane değil",
              "data/kutuphaneler/ozel/kutuphane.json" in adlar and not any("_silinenler" in a for a in adlar))
        check("SQLite yan dosyaları alınmadı", not any(a.endswith(("-wal", "-shm")) for a in adlar))
        check("bilgi dosyası doğru", bilgi["dosya_sayisi"] == 6 and bilgi["kullanici_klasorleri"] == ["7"],
              str(bilgi))

        sonuc = dogrula(z1)
        check("doğrulama geçti", sonuc["tarih"] == t0.isoformat())
        with zipfile.ZipFile(z1) as zf, tempfile.TemporaryDirectory() as t2:
            conn = sqlite3.connect(zf.extract("data/app/app.db", t2))
            satir = conn.execute("SELECT email FROM users").fetchall()
            conn.close()
        check("açık veritabanının commit'li verisi yedekte", satir == [("a@metu.edu.tr",)], str(satir))
        db.close()

        z2 = yedek_al(hedef, kok=kok, ciktisiz=True, simdi=t0 + timedelta(minutes=1))
        with zipfile.ZipFile(z2) as zf:
            adlar2 = set(zf.namelist())
        check("--ciktisiz: exports alınmadı", not any("/exports/" in a for a in adlar2))
        check("--ciktisiz: proje yine yedekte", "data/users/7/projects/P-0001/proje.json" in adlar2)

        try:
            yedek_al(hedef, kok=kok, simdi=t0)
            check("aynı adlı yedeğin üzerine yazılmıyor", False)
        except FileExistsError:
            check("aynı adlı yedeğin üzerine yazılmıyor", True)

        (hedef / "baska_dosya.zip").write_bytes(b"x")
        z3 = yedek_al(hedef, kok=kok, simdi=t0 + timedelta(minutes=2))
        silinen = eskileri_sil(hedef, 2)
        kalan = sorted(p.name for p in hedef.iterdir())
        check("--sakla 2: en eski yedek silindi", silinen == [z1], str(silinen))
        check("--sakla 2: başka dosyalara dokunulmadı",
              kalan == sorted(["baska_dosya.zip", z2.name, z3.name]), str(kalan))
        check("yarım kalan geçici dosya yok", not list(hedef.glob("*.yaziliyor")))

    print("-" * 72)
    print(f"{gecen}/{toplam} kontrol geçti.")
    if gecen != toplam:
        sys.exit(1)


if __name__ == "__main__":
    main()
