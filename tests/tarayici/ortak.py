"""
Tarayıcı testleri için ortak yardımcılar.

Ayarlar ortam değişkenlerinden okunur (tests.run_all bunları kendisi verir):
  MEVZUAT_TEST_URL    sunucu adresi (varsayılan http://127.0.0.1:8502)
  MEVZUAT_TEST_EMAIL  test hesabı (varsayılan domino-test@example.com; yoksa kayıt ekranından açılır)
  MEVZUAT_TEST_SIFRE  test hesabının şifresi
  MEVZUAT_TEST_CIKTI  ekran görüntülerinin yazılacağı klasör (varsayılan tests/tarayici/_cikti)

Her test kendi açtığı projeyi sonunda siler; diğer kullanıcıların verisine dokunmaz.
"""

from __future__ import annotations

import os
import sys
import time
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional, Tuple

BASE = os.environ.get("MEVZUAT_TEST_URL", "http://127.0.0.1:8502").rstrip("/")
EMAIL = os.environ.get("MEVZUAT_TEST_EMAIL", "domino-test@example.com")
SIFRE = os.environ.get("MEVZUAT_TEST_SIFRE", "TestSifre!2026x")
CIKTI = Path(os.environ.get("MEVZUAT_TEST_CIKTI", Path(__file__).resolve().parent / "_cikti"))

# Testlerde kullanılan, alt belgeleri ve bağlı maddeleri olan düzenlenebilir madde
ORNEK_MADDE = "madde:odtu_lisans_m10"

# Etkin öğeyi kimliği, data-act değeri ya da etiket adıyla verir
AKTIF_OGE = "(()=>{const a=document.activeElement;return a?(a.id||a.dataset.act||a.tagName):null})()"

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8")


class Sonuclar:
    """Kontrol sonuçlarını toplar, ekrana yazar ve sonunda çıkış kodunu belirler."""

    def __init__(self) -> None:
        self.kayitlar: List[Tuple[str, bool]] = []
        self.js_hatalari: List[str] = []

    def check(self, ad: str, kosul: Any, ayrinti: str = "") -> None:
        ok = bool(kosul)
        self.kayitlar.append((ad, ok))
        print(f"  [{'GEÇTİ' if ok else 'KALDI'}] {ad}" + (f" — {ayrinti}" if ayrinti else ""), flush=True)

    def bitir(self) -> None:
        gecen = sum(ok for _, ok in self.kayitlar)
        print("JS hataları:", self.js_hatalari or "yok")
        print(f"SONUÇ: {gecen}/{len(self.kayitlar)} kontrol geçti.")
        sys.exit(0 if self.kayitlar and gecen == len(self.kayitlar) else 1)


def wait(page: Any, ifade: str, timeout: int = 15000) -> bool:
    """JS ifadesi doğru olana kadar bekler. CSP, wait_for_function'ı engellediği için yoklama yapılır."""
    son = time.time() + timeout / 1000
    while time.time() < son:
        try:
            if page.evaluate(ifade):
                return True
        except Exception:  # noqa: BLE001 - sayfa yenilenirken değerlendirme düşebilir
            pass
        page.wait_for_timeout(250)
    return False


def api(page: Any, yol: str, govde: Optional[Dict[str, Any]] = None, timeout: int = 60000) -> Dict[str, Any]:
    """Tarayıcının oturum çereziyle API'ye POST isteği atar ve JSON cevabı döndürür."""
    return page.request.post(BASE + yol, data=govde or {}, timeout=timeout).json()


def giris_yap(page: Any) -> None:
    """Test hesabıyla giriş yapar; hesap yoksa önce kayıt olur. Giriş olmazsa testi açık bir mesajla durdurur."""
    page.goto(BASE)
    r = page.request.post(BASE + "/api/auth/login", data={"email": EMAIL, "password": SIFRE})
    if r.status != 200:
        # Kayıt ekranı yalnızca öğrenci hesabı açar; test hesabı bu makinede personel (ilk hesapsa yönetici) olarak açılır
        from app.auth import AuthError, AuthStore

        try:
            AuthStore().create_user(EMAIL, "Tarayıcı Testi", SIFRE, role="auto")
        except AuthError:
            pass
        r = page.request.post(BASE + "/api/auth/login", data={"email": EMAIL, "password": SIFRE})
    if r.status != 200:
        print(f"Test hesabıyla giriş yapılamadı ({EMAIL}, HTTP {r.status}). Kayıt kapalıysa hesabı açın:\n"
              f"  python -m app.manage_users olustur --email {EMAIL} --ad \"Tarayıcı Testi\"")
        sys.exit(2)


@contextmanager
def tarayici(sonuclar: Sonuclar, genislik: int = 1400, yukseklik: int = 900) -> Iterator[Tuple[Any, Any]]:
    """Başsız Chrome açar, JS hatalarını `sonuclar.js_hatalari`na toplar; (tarayıcı, sayfa) verir."""
    from playwright.sync_api import sync_playwright

    CIKTI.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        b = p.chromium.launch(channel="chrome", headless=True)
        try:
            page = b.new_context(viewport={"width": genislik, "height": yukseklik}).new_page()
            page.on("pageerror", lambda e: sonuclar.js_hatalari.append(str(e)))
            yield b, page
        finally:
            b.close()
