"""
Hata yönetimi: istisnaları kullanıcıya gösterilecek Türkçe yanıtlara çevirir.

Kullanıcıya yalnızca kodumuzun bilerek fırlattığı hata mesajları gösterilir; kütüphane ve Python
iç hatalarının ayrıntısı yalnızca sunucu günlüğüne yazılır.
"""
from __future__ import annotations

import linecache
from typing import Optional

import httpx
from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api.deps import PROJECT_ROOT, WorkspaceBusy, logger
from app.auth import AuthError
from src.dilekce.depo import DilekceYok
from src.library.store import KutuphaneHatasi, KutuphaneYok
from src.sartname.isler import SartnameBulunamadi

# Doğrulama hatalarında alan adları kullanıcıya bu etiketlerle gösterilir
_FIELD_LABELS = {
    "email": "E-posta", "password": "Şifre", "full_name": "Ad soyad", "message": "Komut / mesaj",
    "selected_quote": "Seçili alıntı", "new_text": "Madde metni", "note": "Not", "name": "Çalışma adı",
    "gecici_madde_text": "Geçici madde metni", "gecici_madde_no": "Geçici madde numarası",
    "rationale": "Gerekçe", "version_index": "Versiyon", "message_index": "Mesaj",
}


async def _auth_error_handler(_: Request, exc: AuthError) -> JSONResponse:
    return JSONResponse(status_code=400, content={"detail": str(exc)})


async def _kutuphane_hatasi_handler(_: Request, exc: KutuphaneHatasi) -> JSONResponse:
    return JSONResponse(status_code=404 if isinstance(exc, KutuphaneYok) else 400, content={"detail": str(exc)})


async def _sartname_yok_handler(_: Request, exc: SartnameBulunamadi) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": exc.mesaj})


async def _dilekce_yok_handler(_: Request, exc: DilekceYok) -> JSONResponse:
    return JSONResponse(status_code=404, content={"detail": str(exc)})


async def _busy_handler(_: Request, exc: WorkspaceBusy) -> JSONResponse:
    return JSONResponse(
        status_code=409,
        content={
            "detail": "Önceki işleminiz hâlâ sürüyor (ör. yapay zekâ taslak hazırlıyor). Bitince tekrar deneyin.",
            "busy": True,
        },
    )


async def _validation_handler(_: Request, exc: RequestValidationError) -> JSONResponse:
    """Doğrulama hataları kullanıcıya Türkçe ve anlaşılır biçimde döner."""
    msgs = []
    for err in exc.errors()[:3]:
        field = str((err.get("loc") or ["", ""])[-1])
        label = _FIELD_LABELS.get(field, field or "Alan")
        ctx = err.get("ctx") or {}
        if err.get("type") == "string_too_long":
            msgs.append(f"{label} çok uzun (en fazla {ctx.get('max_length')} karakter).")
        elif err.get("type") == "missing":
            msgs.append(f"{label} alanı eksik.")
        else:
            msgs.append(f"{label} alanı geçersiz.")
    return JSONResponse(status_code=422, content={"detail": " ".join(msgs) or "Gönderilen bilgiler geçersiz."})


_PROJECT_CODE_DIRS = (str(PROJECT_ROOT / "app"), str(PROJECT_ROOT / "src"))


def _user_facing_message(exc: Exception) -> Optional[str]:
    """
    Hata mesajı yalnızca BİZİM kodumuzun bilerek fırlattığı bir hataysa kullanıcıya gösterilir.
    Kütüphane / Python iç hataları (ör. "invalid literal for int()", dosya yolları, servis adresleri)
    kullanıcıya gitmez; ayrıntı sunucu günlüğüne yazılır.
    """
    tb = exc.__traceback__
    last = None
    while tb is not None:
        last = tb
        tb = tb.tb_next
    filename = last.tb_frame.f_code.co_filename if last else ""
    if not filename.startswith(_PROJECT_CODE_DIRS):
        return None
    # Kodumuzdaki int("abc") gibi bir çağrı da son çerçeveyi bizim dosyamızda bırakır; bu yüzden
    # hatanın fırlatıldığı satırın gerçekten bir `raise` satırı olması da aranır.
    if not linecache.getline(filename, last.tb_lineno).lstrip().startswith("raise"):
        return None
    msg = str(exc).strip()
    if not msg or "http://" in msg or "https://" in msg or "Traceback" in msg:
        return None
    return msg[:400]


def _internal_error(exc: Exception, status: int = 400) -> JSONResponse:
    logger.warning("İşlem hatası (%s): %s", type(exc).__name__, exc, exc_info=exc)
    return JSONResponse(status_code=status, content={"detail": "İşlem tamamlanamadı. Ayrıntı sunucu günlüğüne yazıldı."})


async def _value_error_handler(_: Request, exc: ValueError) -> JSONResponse:
    msg = _user_facing_message(exc)
    return JSONResponse(status_code=400, content={"detail": msg}) if msg else _internal_error(exc)


async def _upstream_error_handler(_: Request, exc: httpx.HTTPError) -> JSONResponse:
    logger.warning("Dış servis hatası: %s", exc)
    return JSONResponse(
        status_code=502,
        content={"detail": "Yapay zekâ veya veritabanı servisine ulaşılamadı. Lütfen biraz sonra tekrar deneyin."},
    )


async def _runtime_error_handler(_: Request, exc: RuntimeError) -> JSONResponse:
    msg = str(exc)
    if msg.startswith("EvrenLLMClient"):
        logger.warning("LLM yanıtı doğrulanamadı: %s", msg)
        return JSONResponse(
            status_code=502,
            content={"detail": "Yapay zekâ modeli geçerli bir yanıt üretemedi. Komutu biraz daha açık yazıp tekrar deneyin."},
        )
    safe = _user_facing_message(exc)
    return JSONResponse(status_code=400, content={"detail": safe}) if safe else _internal_error(exc)


async def _unexpected_error_handler(_: Request, exc: Exception) -> JSONResponse:
    logger.exception("Beklenmeyen hata")
    return JSONResponse(
        status_code=500,
        content={"detail": "Beklenmeyen bir hata oluştu. Hata kaydı sunucu günlüğüne yazıldı."},
    )


def register_exception_handlers(app: FastAPI) -> None:
    """Hata işleyicilerini uygulamaya kaydeder."""
    app.add_exception_handler(AuthError, _auth_error_handler)
    app.add_exception_handler(KutuphaneHatasi, _kutuphane_hatasi_handler)
    app.add_exception_handler(SartnameBulunamadi, _sartname_yok_handler)
    app.add_exception_handler(DilekceYok, _dilekce_yok_handler)
    app.add_exception_handler(WorkspaceBusy, _busy_handler)
    app.add_exception_handler(RequestValidationError, _validation_handler)
    app.add_exception_handler(ValueError, _value_error_handler)
    app.add_exception_handler(httpx.HTTPError, _upstream_error_handler)
    app.add_exception_handler(RuntimeError, _runtime_error_handler)
    app.add_exception_handler(Exception, _unexpected_error_handler)
