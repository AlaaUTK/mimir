"""Proje uç noktaları (aç, yeni, sil, yeniden adlandır, durum) ve Word / PDF çıktı indirme."""
from __future__ import annotations

from typing import Any, Dict
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse

from app.projects import ProjectNotFound
from app.user_sessions import UserWorkspace
from app.api.deps import (
    _finish,
    _simple_result,
    current_ws,
    ws_locked,
)
from app.api.schemas import (
    OpenArticleRequest,
    ProjectIdRequest,
    ProjectRenameRequest,
)

router = APIRouter()


# ----------------------------------------------------------------------
# Projeler (her proje kalıcı bir kimlik taşır: P-0001, P-0002, …)
# ----------------------------------------------------------------------
@router.post("/api/projects/new")
def post_project_new(ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    """
    Yeni bir proje başlatır; açık proje kendi klasöründe saklı kalır. Kimlik, ilk iş yapıldığında
    (belge veya madde seçilince) verilir; böylece açılıp bırakılan boş projeler birikmez.
    """
    with ws_locked(ws):
        ws.new_project(origin="Yeni proje", lazy=True)
        return _finish(ws)


@router.post("/api/projects/start_article")
def post_project_start_article(req: OpenArticleRequest, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    """
    Kütüphane veya graftan "Bu maddede değişiklik yap": yeni proje + belgeyi aç + maddeyi seç tek
    istekte yapılır; durum ve proje listesi yalnızca bir kez gönderilir.
    """
    madde_id = req.madde_id.strip()
    art = ws.session.doc_loader.get_article(madde_id)
    if not art:
        raise HTTPException(status_code=404, detail="Madde bulunamadı.")
    with ws_locked(ws):
        ws.new_project(origin="Kütüphaneden", lazy=True)
        ws.session.select_document(art.get("mevzuat_id"))
        ws.session.preselect_article(madde_id)
        ws.last_turn_result = _simple_result(
            ws,
            "ARTICLE_PRESELECTED",
            f"{art.get('madde_no', '')} ({art.get('madde_basligi', '')}) seçildi. "
            "Yapmak istediğiniz değişikliği aşağıdaki alana yazın.",
            with_view=False,
        )
        return _finish(ws)


@router.post("/api/projects/open")
def post_project_open(req: ProjectIdRequest, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    with ws_locked(ws):
        try:
            ws.open_project(req.project_id)
        except ProjectNotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        return _finish(ws)


@router.post("/api/projects/delete")
def post_project_delete(req: ProjectIdRequest, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    with ws_locked(ws):
        try:
            ws.delete_project(req.project_id)
        except ProjectNotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        return ws.build_client_state()


@router.post("/api/projects/rename")
def post_project_rename(req: ProjectRenameRequest, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    """Projeye ad verir. Boş ad gönderilirse proje otomatik ada (belge — madde) döner."""
    with ws_locked(ws):
        try:
            ws.rename_project(req.project_id, req.name)
        except ProjectNotFound as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        return ws.build_client_state()


@router.get("/api/projects/{project_id}/status")
def get_project_status(project_id: str, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    """Sohbetteki "Projeye git" bağlantısı için: proje var mı, silindi mi?"""
    return ws.projects.status(project_id)


# Çıktılar indirme anında üretildiği için (birkaç saniye) kilit daha uzun beklenir
DOWNLOAD_LOCK_WAIT_SEC = 60.0


def _user_file(ws: UserWorkspace, filename: str) -> Path:
    with ws_locked(ws, wait=DOWNLOAD_LOCK_WAIT_SEC):
        file_path = ws.resolve_export(filename)
    if file_path is None:
        raise HTTPException(status_code=404, detail="Dosya bulunamadı. Lütfen çıktıyı yeniden oluşturun.")
    return file_path


@router.get("/api/download_docx/{filename}")
def download_docx(filename: str, ws: UserWorkspace = Depends(current_ws)) -> FileResponse:
    fp = _user_file(ws, filename)
    return FileResponse(
        path=str(fp),
        filename=fp.name,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )


@router.get("/api/download_pdf/{filename}")
def download_pdf(filename: str, ws: UserWorkspace = Depends(current_ws)) -> FileResponse:
    fp = _user_file(ws, filename)
    return FileResponse(path=str(fp), filename=fp.name, media_type="application/pdf")
