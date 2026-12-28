"""Seçili mevzuat kütüphanesinin okuma uç noktaları (belge listesi ve belge metni)."""
from __future__ import annotations

from typing import Any, Dict, Optional

from fastapi import APIRouter, Depends, HTTPException

from app.api.deps import current_user, current_ws, registry
from app.user_sessions import UserWorkspace

router = APIRouter()


@router.get("/api/corpus")
def get_corpus(ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    """Kullanıcının seçili kütüphanesi: belgeler ve sayılar."""
    return registry.corpus_info(ws.kutuphane)


@router.get("/api/library/document")
def get_library_document(
    mevzuat_id: str, kutuphane: Optional[str] = None, ws: UserWorkspace = Depends(current_ws),
    user: Dict[str, Any] = Depends(current_user),
) -> Dict[str, Any]:
    """Belgenin tamamı. `kutuphane` verilmezse kullanıcının seçili kütüphanesinden okunur."""
    k = ws.kutuphane if kutuphane in (None, "", ws.kutuphane.id) else registry.kutuphane_al(user, kutuphane)
    doc = k.doc_loader.get_full_document(mevzuat_id)
    if not doc:
        raise HTTPException(status_code=404, detail="Mevzuat belgesi bulunamadı.")
    return doc
