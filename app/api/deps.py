"""
API katmanının ortak parçaları: günlük ayarı, paylaşılan bileşenler (kullanıcı deposu, çalışma alanı
kayıt defteri) ve uç noktaların kullandığı bağımlılıklar (`current_user`, `current_ws`, `ws_locked`).

`.env` bu modül yüklenirken okunur; app.auth içindeki SESSION_TTL_HOURS gibi ayarlar modül
yüklenirken okunduğu için app.auth'tan önce yüklenmesi gerekir.
"""
from __future__ import annotations

from contextlib import contextmanager
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
from datetime import date
import threading
from typing import Any, Dict, Optional

from dotenv import load_dotenv
from fastapi import Depends, HTTPException, Request

PROJECT_ROOT = Path(__file__).resolve().parents[2]
load_dotenv(PROJECT_ROOT / ".env")

from app.auth import (  # noqa: E402
    APP_DATA_DIR,
    OGRENCI,
    REVOKED_BY_ADMIN,
    REVOKED_DEACTIVATED,
    REVOKED_OTHER_LOGIN,
    REVOKED_PASSWORD_CHANGE,
    SESSION_COOKIE_NAME,
    AuthStore,
)
from app.user_sessions import UserWorkspace, WorkspaceRegistry  # noqa: E402

_LOG_FORMAT = "%(asctime)s %(levelname)s [%(name)s] %(message)s"
logging.basicConfig(level=logging.INFO, format=_LOG_FORMAT)
# Sunucu günlüğü konsolun yanında dosyaya da yazılır (pencere kapansa da kaybolmaz).
# Dosya 2 MB'ı geçince döndürülür; en fazla 5 eski dosya tutulur.
LOGS_DIR = APP_DATA_DIR / "logs"
LOGS_DIR.mkdir(parents=True, exist_ok=True)
if not any(isinstance(h, RotatingFileHandler) for h in logging.getLogger().handlers):
    _file_handler = RotatingFileHandler(
        LOGS_DIR / "sunucu.log", maxBytes=2 * 1024 * 1024, backupCount=5, encoding="utf-8"
    )
    _file_handler.setFormatter(logging.Formatter(_LOG_FORMAT))
    _file_handler.setLevel(logging.INFO)
    logging.getLogger().addHandler(_file_handler)
logger = logging.getLogger("mevzuat.api")

# Çalışma alanı kilidi en fazla bu kadar beklenir; uzun bir işlem sürüyorsa istek bekletilmeden
# "işlem sürüyor" yanıtı (409) alır.
LOCK_WAIT_SEC = 1.5


class WorkspaceBusy(Exception):
    """Kullanıcının masasında başka bir işlem sürüyor."""

STATIC_DIR = PROJECT_ROOT / "app" / "static"


auth_store = AuthStore()
registry = WorkspaceRegistry()


def _env_flag(name: str, default: str = "false") -> bool:
    return os.getenv(name, default).strip().lower() in ("1", "true", "evet", "yes")


# HTTPS arkasında çalışırken `.env` içinde COOKIE_SECURE=true yapılmalı (çerez yalnızca HTTPS'te gider)
COOKIE_SECURE = _env_flag("COOKIE_SECURE")
MAX_CHATS_PER_USER = 2  # kullanıcı başına aynı anda cevap üretilen en fazla sohbet


def _client_info(request: Request) -> Dict[str, Optional[str]]:
    return {
        "ip": request.client.host if request.client else None,
        "user_agent": request.headers.get("user-agent"),
    }


_REVOKED_MESSAGES = {
    REVOKED_OTHER_LOGIN: "Hesabınıza başka bir cihaz veya tarayıcıdan giriş yapıldığı için bu oturum kapatıldı.",
    REVOKED_PASSWORD_CHANGE: "Şifreniz değiştirildiği için oturumunuz kapatıldı. Lütfen yeni şifrenizle giriş yapın.",
    REVOKED_DEACTIVATED: "Hesabınız sistem yöneticisi tarafından devre dışı bırakıldı.",
    REVOKED_BY_ADMIN: "Oturumunuz sistem yöneticisi tarafından kapatıldı. Lütfen yeniden giriş yapın.",
}


# Öğrenci hesabına açık uçlar. Listede olmayan her uç öğrenciye kapalıdır; yeni eklenen bir uç da
# buraya yazılmadıkça kapalı doğar.
OGRENCI_UCLARI = {
    ("GET", "/"), ("GET", "/health"),
    ("GET", "/api/auth/config"), ("GET", "/api/auth/me"),
    ("POST", "/api/auth/login"), ("POST", "/api/auth/logout"), ("POST", "/api/auth/register"),
    # Seçili kütüphane ve cevabın dayandığı maddeyi açmak (yalnızca okuma)
    ("GET", "/api/state"), ("GET", "/api/corpus"), ("GET", "/api/library/document"),
    ("GET", "/api/kutuphaneler"), ("POST", "/api/kutuphaneler/{kimlik}/sec"),
    # Soru sorma
    ("GET", "/api/chat/conversations"), ("GET", "/api/chat/conversations/{conversation_id}"),
    ("DELETE", "/api/chat/conversations/{conversation_id}"),
    ("POST", "/api/chat/ask"), ("POST", "/api/chat/ask_stream"),
    # Sık sorulanlar ve cevaplanamayan soruyu birime iletme
    ("GET", "/api/destek/sss"), ("POST", "/api/destek/ilet"),
}
OGRENCI_ON_EKLERI = ("/api/dilekce",)  # dilekçe yardımcısının bütün uçları


def _oturum(request: Request) -> Optional[Dict[str, Any]]:
    """İsteğin kullanıcısı; aynı istekte veritabanı bir kez okunur."""
    if not hasattr(request.state, "kullanici"):
        request.state.kullanici = auth_store.get_user_by_token(request.cookies.get(SESSION_COOKIE_NAME))
    return request.state.kullanici


def ogrenci_siniri(request: Request) -> None:
    """Bütün yönlendiricilere bağlanır (app/main.py): öğrenciyi yalnızca izin listesindeki uçlara bırakır."""
    user = _oturum(request)
    if not user or user.get("role") != OGRENCI:
        return
    yol = getattr(request.scope.get("route"), "path", request.url.path)
    if (request.method, yol) in OGRENCI_UCLARI or any(yol == e or yol.startswith(e + "/") for e in OGRENCI_ON_EKLERI):
        return
    raise HTTPException(status_code=403, detail="Bu bölüm okul çalışanlarına açıktır.")


class GunlukSinir:
    """
    Öğrenci başına günlük yapay zekâ isteği sınırı: tek hesap okulun API kredisini tüketmesin. Sayaç bellektedir,
    sunucu yeniden başlayınca sıfırlanır. `.env`: OGRENCI_GUNLUK_SINIR (varsayılan 60; 0 = sınırsız).
    """

    def __init__(self) -> None:
        self._kilit = threading.Lock()
        self._gun = date.today()
        self._sayac: Dict[int, int] = {}

    def kullan(self, user: Dict[str, Any]) -> None:
        if user.get("role") != OGRENCI:
            return
        try:
            sinir = int(os.getenv("OGRENCI_GUNLUK_SINIR", "60"))
        except ValueError:
            sinir = 60
        if sinir <= 0:
            return
        with self._kilit:
            if self._gun != date.today():
                self._gun, self._sayac = date.today(), {}
            n = self._sayac.get(int(user["id"]), 0)
            if n >= sinir:
                raise HTTPException(status_code=429, detail=f"Bugünkü kullanım sınırına ulaştınız ({sinir} istek). Yarın yeniden deneyebilirsiniz.")
            self._sayac[int(user["id"])] = n + 1


gunluk_sinir = GunlukSinir()


def current_user(request: Request) -> Dict[str, Any]:
    token = request.cookies.get(SESSION_COOKIE_NAME)
    user = _oturum(request)
    if not user:
        reason = auth_store.revoked_reason(token)
        raise HTTPException(
            status_code=401,
            detail=_REVOKED_MESSAGES.get(reason or "", "Oturumunuzun süresi doldu veya giriş yapılmadı."),
        )
    return user


def current_ws(user: Dict[str, Any] = Depends(current_user)) -> UserWorkspace:
    return registry.get(user)


@contextmanager
def ws_locked(ws: UserWorkspace, wait: float = LOCK_WAIT_SEC):
    """
    Çalışma alanı kilidini en fazla `wait` saniye bekler; alınamazsa WorkspaceBusy (409) fırlatır.
    Böylece uzun bir LLM işlemi sürerken aynı kullanıcının diğer istekleri askıda kalmaz, hemen
    "işlem sürüyor" yanıtı alır. Kilit alındığında, bekleyen bir "yeni giriş" sıfırlaması varsa
    önce o uygulanır.
    """
    if not ws.lock.acquire(timeout=wait):
        raise WorkspaceBusy()
    try:
        if ws.fresh_pending:
            ws.fresh_pending = False
            ws.start_fresh()
        yield
    finally:
        ws.lock.release()


def _finish(ws: UserWorkspace) -> Dict[str, Any]:
    """Değişiklik yapan her işlemin sonunda: otomatik kaydet ve güncel durumu döndür."""
    ws.autosave()
    return ws.build_client_state()


def _simple_result(ws: UserWorkspace, action: str, message: str, with_view: bool = True) -> Dict[str, Any]:
    session = ws.session
    return {
        "turn_action": action,
        "status_message": message,
        "comparison_view": session.get_active_comparison_view() if (with_view and session.active_madde_id) else None,
        "docx_path": session.consolidated_docx_path,
        "metrics": {"total_turn_latency_ms": 0.0},
    }
