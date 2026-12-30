"""Yönetici paneli ve Model Ayarları uç noktaları (yalnızca yönetici rolü)."""
from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException

from app.admin import build_admin_overview
from src.agents import model_settings
from app.api.deps import (
    auth_store,
    current_user,
    logger,
    registry,
)
from app.api.schemas import (
    ModelSettingRequest,
    RolRequest,
)

router = APIRouter()


# ----------------------------------------------------------------------
# Yönetici paneli (salt okunur) ve Model Ayarları sayfası (yalnızca yönetici rolü)
# ----------------------------------------------------------------------
def admin_user(user: Dict[str, Any] = Depends(current_user)) -> Dict[str, Any]:
    if user.get("role") != "yonetici":
        raise HTTPException(status_code=403, detail="Bu sayfa yalnızca yöneticilere açıktır.")
    return user


@router.get("/api/admin/overview")
def get_admin_overview(_: Dict[str, Any] = Depends(admin_user)) -> Dict[str, Any]:
    return build_admin_overview(auth_store, registry.corpus_info())


@router.post("/api/admin/kullanici/{user_id}/rol")
def post_kullanici_rol(user_id: int, req: RolRequest, admin: Dict[str, Any] = Depends(admin_user)) -> Dict[str, Any]:
    """Hesap türünü değiştirir; bekleyen personel başvurusunu onaylamak da budur (rol: kullanici)."""
    if int(admin["id"]) == user_id and req.rol != admin["role"]:
        raise HTTPException(status_code=400, detail="Kendi yetkinizi değiştiremezsiniz. Bunu başka bir yönetici yapabilir.")
    user = auth_store.set_role(user_id, req.rol)
    auth_store.log_event("ROL_DEGISTI", email=user["email"], user_id=user_id, detail=f"{req.rol} · {admin['email']}")
    logger.info("Rol değişti: %s -> %s (%s)", user["email"], req.rol, admin["email"])
    return build_admin_overview(auth_store, registry.corpus_info())


@router.post("/api/admin/kullanici/{user_id}/talep_reddet")
def post_talep_reddet(user_id: int, admin: Dict[str, Any] = Depends(admin_user)) -> Dict[str, Any]:
    user = auth_store.personel_talebini_reddet(user_id)
    auth_store.log_event("PERSONEL_REDDEDILDI", email=user["email"], user_id=user_id, detail=admin["email"])
    return build_admin_overview(auth_store, registry.corpus_info())


def _model_settings_payload() -> Dict[str, Any]:
    return {"groups": model_settings.describe()}


@router.get("/api/admin/model_settings")
def get_model_settings(_: Dict[str, Any] = Depends(admin_user)) -> Dict[str, Any]:
    return _model_settings_payload()


@router.post("/api/admin/model_settings")
def post_model_setting(req: ModelSettingRequest, user: Dict[str, Any] = Depends(admin_user)) -> Dict[str, Any]:
    """Bir ayarı değiştirir (kalıcı; bir sonraki istekten itibaren bütün kullanıcılar için geçerli)."""
    try:
        model_settings.set_value(req.key, req.value)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    logger.info("Model ayarı: %s=%r (%s)", req.key, req.value, user.get("email"))
    return _model_settings_payload()


@router.post("/api/admin/model_settings/reset")
def post_model_settings_reset(user: Dict[str, Any] = Depends(admin_user)) -> Dict[str, Any]:
    model_settings.reset_all()
    logger.info("Model ayarları varsayılana döndürüldü (%s)", user.get("email"))
    return _model_settings_payload()
