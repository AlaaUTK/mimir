"""
Sürüm tutarlılığı testi (tests/test_surum.py). LLM ve sunucu gerekmez.

`app/version.py`'deki APP_VERSION'ın FastAPI uygulamasında, run.bat'te ve arayüzde (yan menü
yazısı ve bütün `?v=` önbellek parametreleri) aynı olduğunu denetler.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from app.version import APP_VERSION  # noqa: E402


def main() -> None:
    gecen, toplam = 0, 0

    def check(ad: str, kosul: bool, ayrinti: str = "") -> None:
        nonlocal gecen, toplam
        toplam += 1
        gecen += bool(kosul)
        print(f"  [{'OK' if kosul else 'HATA'}] {ad}" + (f" ({ayrinti})" if ayrinti and not kosul else ""))

    print("=" * 72)
    print(f"SÜRÜM TUTARLILIĞI TESTİ (APP_VERSION = {APP_VERSION})")
    print("=" * 72)
    check("sürüm X.Y.Z biçiminde", re.fullmatch(r"\d+\.\d+\.\d+", APP_VERSION) is not None, APP_VERSION)

    from app.main import app

    check("FastAPI sürümü", app.version == APP_VERSION, app.version)
    check("FastAPI başlığı", f"v{APP_VERSION}" in app.title, app.title)

    bat = (PROJECT_ROOT / "run.bat").read_text(encoding="utf-8")
    bat_surumler = set(re.findall(r"v(\d+\.\d+(?:\.\d+)?)", bat))
    check("run.bat", bat_surumler == {APP_VERSION}, str(bat_surumler))

    html = (PROJECT_ROOT / "app/static/index.html").read_text(encoding="utf-8")
    v_parametreleri = re.findall(r"\?v=([\w.]+)", html)
    check("index.html ?v= parametreleri var", len(v_parametreleri) >= 14, str(len(v_parametreleri)))
    check("index.html ?v= parametreleri aynı sürüm", set(v_parametreleri) == {APP_VERSION}, str(set(v_parametreleri)))
    check("index.html yan menü yazısı", f"Mimir v{APP_VERSION}<" in html)

    print("-" * 72)
    print(f"{gecen}/{toplam} kontrol geçti.")
    if gecen != toplam:
        sys.exit(1)


if __name__ == "__main__":
    main()
