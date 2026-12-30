"""
Mimir — Çok Kullanıcılı, Girişli FastAPI Sunucusu (app/main.py).

Bu sunucu:
  - `/` adresinde tek sayfalık kurumsal arayüzü (giriş ekranı + çalışma alanı) sunar,
  - `/api/auth/*` uç noktalarıyla kullanıcı kaydı, giriş ve çıkış işlemlerini yönetir,
  - Diğer tüm `/api/*` uç noktalarında giriş yapmış kullanıcının KENDİ çalışma alanını
    (`UserWorkspace`) kullanır; böylece birden fazla kişi aynı anda birbirini etkilemeden çalışır,
  - Word / PDF çıktılarını yalnızca dosyanın sahibi olan kullanıcıya indirir.

Bu dosya yalnızca uygulamayı kurar: güvenlik ara katmanı, statik dosyalar, hata işleyicileri ve
router'lar. Uç noktalar `app/api/routers/` altında konu başlıklarına göre ayrılmıştır; ortak
bağımlılıklar `app/api/deps.py`, istek modelleri `app/api/schemas.py`, hata yönetimi
`app/api/errors.py` içindedir.
"""
from __future__ import annotations

from pathlib import Path
import sys

from fastapi import Depends, FastAPI, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

# app.api.deps ilk yüklenen modüldür: `.env` dosyasını diğer app/src modüllerinden önce okur
from app.api.deps import COOKIE_SECURE, STATIC_DIR, _env_flag, ogrenci_siniri  # noqa: E402
from app.api.errors import register_exception_handlers  # noqa: E402
from app.api.routers import admin, auth, cascade, chat, destek, dilekce, editor, kutuphaneler, library, projects, review, sartname  # noqa: E402
from app.version import APP_VERSION  # noqa: E402

# Otomatik API belgeleri (/docs, /redoc, /openapi.json) varsayılan olarak kapalıdır;
# geliştirme sırasında `.env` içinde ENABLE_API_DOCS=true ile açılabilir.
_API_DOCS = _env_flag("ENABLE_API_DOCS")
MAX_BODY_BYTES = 2 * 1024 * 1024  # istek gövdesi üst sınırı

app = FastAPI(
    title=f"Mimir v{APP_VERSION} — Çok Kullanıcılı Mevzuat Çalışma Alanı",
    version=APP_VERSION,
    docs_url="/docs" if _API_DOCS else None,
    redoc_url="/redoc" if _API_DOCS else None,
    openapi_url="/openapi.json" if _API_DOCS else None,
)

# Tarayıcı güvenlik başlıkları. Graf kütüphanesi (vis-network) app/static/vendor/ altından
# sunulur, dışarıdan betik yüklenmez. Arayüz şablonları satır içi stil kullandığı için
# style-src'de 'unsafe-inline' gereklidir.
_CSP = (
    "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; "
    "img-src 'self' data: blob:; font-src 'self' data:; connect-src 'self'; object-src 'none'; "
    "base-uri 'self'; form-action 'self'; frame-ancestors 'none'"
)
_SECURITY_HEADERS = {
    "Content-Security-Policy": _CSP,
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "same-origin",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
}


@app.middleware("http")
async def _security_middleware(request: Request, call_next):
    # Çok büyük istek gövdeleri okunmadan reddedilir
    length = request.headers.get("content-length")
    # Kütüphaneye belge yükleme kendi sınırını uygular (kutuphaneler.MAX_BELGE_BYTES)
    belge_yukleme = request.method == "POST" and request.url.path.startswith("/api/kutuphaneler/") and request.url.path.endswith("/belge")
    sinir = kutuphaneler.MAX_BELGE_BYTES if belge_yukleme else MAX_BODY_BYTES
    # Şartname, teklif ve zeyilname yüklemesinin sınırı da ayrıdır (sartname.MAX_DOSYA_BYTES)
    if request.url.path.startswith("/api/sartname/") and request.url.path.endswith("/yukle"):
        sinir = sartname.MAX_DOSYA_BYTES
    if length and length.isdigit() and int(length) > sinir:
        return JSONResponse(status_code=413, content={"detail": "Gönderilen veri çok büyük."})
    response = await call_next(request)
    for key, value in _SECURITY_HEADERS.items():
        response.headers.setdefault(key, value)
    if COOKIE_SECURE:
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000")
    if request.url.path.startswith("/api/"):
        response.headers.setdefault("Cache-Control", "no-store")
    elif request.url.path.startswith("/static/") and response.status_code == 200:
        # Tarayıcı dosyayı saklar ama her açılışta değişip değişmediğini sorar (ETag; değişmediyse
        # 304 döner, dosya yeniden inmez). Böylece arayüz değişikliği sürüm artmadan da görünür.
        response.headers.setdefault("Cache-Control", "no-cache")
    elif request.url.path == "/":
        # Sürüm etiketlerini taşıyan sayfa önbellekten gelmemeli; yoksa yeni sürüm görünmez
        response.headers.setdefault("Cache-Control", "no-cache")
    return response


# Yanıtlar sıkıştırılır (graf verisi, vis-network, durum JSON'u 5–10 kat küçülür). Sohbet akışı
# (text/event-stream) Starlette'in varsayılan listesiyle hariç tutulur, yoksa akış tamponlanırdı.
# Word / PDF zaten sıkıştırılmış biçimler olduğundan yeniden sıkıştırılmaz.
_GZIP_EXCLUDE = (
    "text/event-stream", "application/pdf",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/zip", "application/gzip", "image/png", "image/jpeg", "image/gif", "image/webp",
    "font/woff", "font/woff2",
)
app.add_middleware(GZipMiddleware, minimum_size=1024, exclude_content_types=_GZIP_EXCLUDE)
# CORS ara katmanı bilinçli olarak yoktur: arayüz aynı adresten sunulur. Başka kökenlere izin
# vermek (ör. allow_origins=["*"]) herhangi bir sitenin kullanıcının oturumuyla API'yi çağırmasına yol açar.
app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

register_exception_handlers(app)

for _router in (
    auth.router, library.router, kutuphaneler.router, admin.router, editor.router, cascade.router, review.router, chat.router, projects.router,
    sartname.router, dilekce.router, destek.router,
):
    app.include_router(_router, dependencies=[Depends(ogrenci_siniri)])


if __name__ == "__main__":
    import uvicorn

    uvicorn.run("app.main:app", host="127.0.0.1", port=8501)
