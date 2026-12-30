"""Arayüz sayfası, sağlık kontrolü ve kimlik doğrulama uç noktaları (`/`, `/health`, `/api/auth/*`)."""
from __future__ import annotations

import re
import time
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse

from app.auth import (
    OGRENCI,
    SESSION_COOKIE_NAME,
    SESSION_TTL_HOURS,
    AuthError,
    RateLimitedError,
    registration_allowed,
)
from app.api.deps import (
    LOCK_WAIT_SEC,
    COOKIE_SECURE,
    STATIC_DIR,
    _client_info,
    auth_store,
    current_user,
    logger,
    registry,
)
from app.version import APP_VERSION
from app.api.schemas import (
    LoginRequest,
    RegisterRequest,
)

router = APIRouter()


# ----------------------------------------------------------------------
# Sayfa ve kimlik doğrulama
# ----------------------------------------------------------------------
_STATIC_LINK_RE = re.compile(r'(/static/([^"?]+)\?v=[^"]+)')


def _icerik_etiketi(m: re.Match) -> str:
    """Dosya adresine son değişiklik zamanını ekler: dosya değişince adresi de değişir, tarayıcı eski kopyayı kullanamaz."""
    path = STATIC_DIR / m.group(2)
    return f"{m.group(1)}-{path.stat().st_mtime_ns:x}" if path.is_file() else m.group(1)


@router.get("/", response_class=HTMLResponse)
def serve_index() -> HTMLResponse:
    index_path = STATIC_DIR / "index.html"
    if not index_path.exists():
        raise HTTPException(status_code=404, detail="index.html bulunamadı.")
    return HTMLResponse(content=_STATIC_LINK_RE.sub(_icerik_etiketi, index_path.read_text(encoding="utf-8")))


_STARTED_AT = time.time()


@router.get("/health")
def health() -> JSONResponse:
    """İzleme sistemleri için sağlık kontrolü (girişsiz). Kullanıcı verisi veya ayar bilgisi döndürmez;
    çalışan sürüm bilgisi (ör. 1.0.0) döner.

    Veritabanı okunamıyor ya da mevzuat külliyatı yüklenmemişse 503 döner. LLM servisi çağrılmaz;
    böylece kontrol hızlı ve ücretsizdir.
    """
    checks: Dict[str, bool] = {}
    try:
        with auth_store._connect() as conn:
            conn.execute("SELECT 1").fetchone()
        checks["veritabani"] = True
    except Exception:  # noqa: BLE001
        logger.exception("Sağlık kontrolü: veritabanına erişilemedi")
        checks["veritabani"] = False
    try:
        checks["kulliyat"] = bool(registry.kutuphaneler.al().doc_loader.documents_by_id)
    except Exception:  # noqa: BLE001
        logger.exception("Sağlık kontrolü: ana kütüphane yüklenemedi")
        checks["kulliyat"] = False
    healthy = all(checks.values())
    return JSONResponse(
        status_code=200 if healthy else 503,
        content={
            "durum": "ok" if healthy else "sorunlu",
            "surum": APP_VERSION,
            "kontroller": checks,
            "calisma_suresi_sn": int(time.time() - _STARTED_AT),
        },
        headers={"Cache-Control": "no-store"},
    )


@router.get("/api/auth/config")
def auth_config() -> Dict[str, Any]:
    return {"registration_allowed": registration_allowed()}


@router.post("/api/auth/register")
def auth_register(req: RegisterRequest, request: Request) -> Dict[str, Any]:
    info = _client_info(request)
    if not registration_allowed():
        auth_store.log_event("KAYIT_REDDEDILDI", email=req.email, detail="kayıt kapalı", **info)
        raise HTTPException(status_code=403, detail="Yeni hesap oluşturma kapalı. Lütfen sistem yöneticisine başvurun.")
    # Sistemdeki ilk hesap otomatik olarak yönetici olur ("auto": karar veritabanı işlemi içinde verilir)
    try:
        auth_store.check_register_limit(info["ip"])  # IP başına kayıt sınırı
        user = auth_store.create_user(
            req.email, req.full_name, req.password, role="auto", varsayilan_rol=OGRENCI,
            birim=req.birim if req.tur == "personel" else "", personel_talebi=req.tur == "personel",
        )
        auth_store.note_registration(info["ip"])
    except AuthError as exc:
        auth_store.log_event("KAYIT_BASARISIZ", email=req.email, detail=exc.reason or str(exc), **info)
        raise
    auth_store.log_event("KAYIT", email=user["email"], user_id=user["id"], detail=f"rol: {user['role']}" + (" · personel onayı bekliyor" if user["personel_talebi"] else ""), **info)
    logger.info("Yeni kullanıcı kaydı: %s (%s) ip=%s", user["email"], user["role"], info["ip"])
    return {"user": user}


@router.post("/api/auth/login")
def auth_login(req: LoginRequest, request: Request, response: Response) -> Dict[str, Any]:
    info = _client_info(request)
    try:
        user, token, revoked = auth_store.authenticate(req.email, req.password, ip=info["ip"])
    except RateLimitedError as exc:
        auth_store.log_event("GIRIS_ENGELLENDI", email=req.email, detail=exc.reason, **info)
        logger.warning("Giriş engellendi (çok sayıda hatalı deneme): %s ip=%s", req.email, info["ip"])
        raise
    except AuthError as exc:
        auth_store.log_event("GIRIS_BASARISIZ", email=req.email, detail=exc.reason, **info)
        logger.info("Başarısız giriş: %s (%s) ip=%s", req.email, exc.reason, info["ip"])
        raise
    auth_store.log_event("GIRIS", email=user["email"], user_id=user["id"], **info)
    if revoked:
        auth_store.log_event(
            "OTURUM_KAPATILDI",
            email=user["email"],
            user_id=user["id"],
            detail=f"yeni giriş nedeniyle {revoked} eski oturum kapatıldı",
            **info,
        )
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        max_age=SESSION_TTL_HOURS * 3600,
        httponly=True,  # JavaScript çereze erişemez
        secure=COOKIE_SECURE,  # HTTPS'te yalnızca şifreli bağlantıda gönderilir
        samesite="strict",  # Başka sitelerden gelen isteklerde çerez gönderilmez (CSRF koruması)
        path="/",
    )
    # Her girişte masa boş açılır; açık proje kendi klasöründe kayıtlı olarak bekler.
    # Eski oturumun uzun bir işlemi sürüyorsa giriş bekletilmez: sıfırlama, masa boşalınca yapılır.
    ws = registry.get(user)
    if ws.lock.acquire(timeout=LOCK_WAIT_SEC):
        try:
            ws.fresh_pending = False
            ws.start_fresh()
        finally:
            ws.lock.release()
    else:
        ws.fresh_pending = True
    logger.info("Giriş: %s ip=%s (kapatılan eski oturum: %d)", user["email"], info["ip"], revoked)
    return {"user": user}


@router.post("/api/auth/logout")
def auth_logout(request: Request, response: Response) -> Dict[str, Any]:
    user = auth_store.logout(request.cookies.get(SESSION_COOKIE_NAME))
    if user:
        auth_store.log_event("CIKIS", email=user["email"], user_id=user["id"], **_client_info(request))
        logger.info("Çıkış: %s", user["email"])
        # Açık proje kaydedilir ve çalışma alanı bellekten atılır (arka planda iş sürüyorsa
        # bırakılır; boştaki çalışma alanı taraması onu daha sonra atar)
        registry.release(user["id"])
    response.delete_cookie(SESSION_COOKIE_NAME, path="/")
    return {"ok": True}


@router.get("/api/auth/me")
def auth_me(user: Dict[str, Any] = Depends(current_user)) -> Dict[str, Any]:
    return {"user": user}
