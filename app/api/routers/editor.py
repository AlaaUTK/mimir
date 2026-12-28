"""Düzenleme masası uç noktaları: komut, elle düzenleme, karar, madde ve belge açma, tam kontrol.

Bağlı madde (domino) ve eş madde uç noktaları cascade.py'dedir.
"""
from __future__ import annotations

from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException

from app.user_sessions import UserWorkspace
from app.api.deps import (
    _finish,
    _simple_result,
    current_ws,
    registry,
    ws_locked,
)
from app.api.schemas import (
    TurnRequest,
    ManualEditRequest,
    OpenArticleRequest,
    ArticleDecisionRequest,
    SelectDocumentRequest,
    TransitionalApproveRequest,
)

router = APIRouter()


# ----------------------------------------------------------------------
# Kullanıcının çalışma alanı
# ----------------------------------------------------------------------
@router.get("/api/state")
def get_state(ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    with ws_locked(ws):
        return ws.build_client_state()


@router.post("/api/prepare_turn")
def post_prepare_turn(req: TurnRequest, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    msg = (req.message or "").strip()
    if not msg:
        raise HTTPException(status_code=400, detail="Boş komut gönderilemez.")
    with ws_locked(ws):
        prep = ws.orchestrator.prepare_turn_target(msg)
        if not prep.get("is_fast_undo") and not prep.get("target_madde_id"):
            ws.pending_adaptation_madde_id = None
            ws.last_turn_result = _simple_result(
                ws,
                "TARGET_SEARCHING",
                "Komutun hangi maddeye ait olduğu belirlenemedi; aday maddeler aranıyor...",
                with_view=False,
            )
        elif not prep.get("is_fast_undo"):
            target_id = prep.get("target_madde_id")
            ws.pending_adaptation_madde_id = target_id
            art = ws.session.doc_loader.get_article(target_id) if target_id else {}
            art = art or {}
            ws.last_turn_result = _simple_result(
                ws,
                "TARGET_LOCATED_EDITING",
                f"Hedef madde bulundu: {art.get('mevzuat_adi', '')} — {art.get('madde_no', '')} "
                f"({art.get('madde_basligi', '')}). Düzenleme hazırlanıyor...",
            )
        else:
            ws.pending_adaptation_madde_id = None
        return ws.build_client_state()


@router.post("/api/preselect_article")
def post_preselect_article(req: OpenArticleRequest, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    with ws_locked(ws):
        ws.pending_adaptation_madde_id = None
        art = ws.session.preselect_article(req.madde_id)
        if art is None:
            ws.last_turn_result = _simple_result(
                ws, "ARTICLE_DESELECTED", "Madde seçimi kaldırıldı.", with_view=False
            )
        else:
            ws.last_turn_result = _simple_result(
                ws,
                "ARTICLE_PRESELECTED",
                f"{art.get('madde_no', '')} ({art.get('madde_basligi', '')}) seçildi. "
                "Yapmak istediğiniz değişikliği aşağıdaki alana yazın.",
                with_view=False,
            )
        return _finish(ws)


@router.post("/api/turn")
def post_turn(req: TurnRequest, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    msg = (req.message or "").strip()
    if not msg:
        raise HTTPException(status_code=400, detail="Boş komut gönderilemez.")
    quote = (req.selected_quote or "").strip() or None
    with ws_locked(ws):
        ws.pending_adaptation_madde_id = None
        res = ws.orchestrator.process_turn(msg, selected_quote=quote)
        # "Etkilenen maddeleri de düzelt" komutu ana maddeyi onayladıysa ilk bağlı maddenin taslağı istenir
        ws.pending_adaptation_madde_id = res.get("needs_llm_adaptation_for")
        ws.last_turn_result = res
        logged_msg = f"[Seçili Alıntı: \"{quote[:80]}\"] {msg}" if quote else msg
        ws.record_turn(logged_msg, res)
        return _finish(ws)


@router.post("/api/manual_edit")
def post_manual_edit(req: ManualEditRequest, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    new_txt = (req.new_text or "").strip()
    if not new_txt:
        raise HTTPException(status_code=400, detail="Madde metni boş olamaz.")
    with ws_locked(ws):
        ws.pending_adaptation_madde_id = None
        res = ws.orchestrator.apply_manual_edit(new_txt, req.note or "")
        ws.last_turn_result = res
        if res.get("turn_action") != "MANUAL_EDIT_NO_CHANGE":
            note = (req.note or "").strip()
            ws.record_turn(f"[Manuel Düzenleme] {note or 'Taslak metin elle düzenlendi.'}", res)
        return _finish(ws)


@router.post("/api/undo")
def post_undo(ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    with ws_locked(ws):
        res = ws.orchestrator.undo_step()
        ws.last_turn_result = res
        ws.record_turn("[Geri Al] Bir önceki versiyona dönüldü", res)
        return _finish(ws)


@router.post("/api/decision")
def post_decision(req: ArticleDecisionRequest, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    if req.decision not in ("ONAYLANDI", "ONAYLANMADI"):
        raise HTTPException(status_code=400, detail="Geçersiz karar.")
    with ws_locked(ws):
        session = ws.session
        active_before = session.active_madde_id
        dec_res = session.record_article_decision(req.decision)
        ws.pending_adaptation_madde_id = dec_res.get("needs_llm_adaptation_for")
        cached = (
            (session.get_cached_context(session.active_madde_id) if session.active_madde_id else None)
            or (session.get_cached_context(active_before) if active_before else None)
            or (session.get_cached_context(session.primary_madde_id) if session.primary_madde_id else None)
            or {}
        )
        res_bundle = {
            "turn_action": dec_res["action"],
            "status_message": dec_res["message"],
            "comparison_view": session.get_active_comparison_view() if session.active_madde_id else {},
            "impact_analysis": cached.get("impact_analysis") or {},
            "conflict_report": None,
            "advisor_response": None,
            "draft_output": None,
            "docx_path": dec_res.get("consolidated_docx_path"),
            "metrics": {"total_turn_latency_ms": 0.0},
        }
        ws.last_turn_result = res_bundle
        label_tr = "Düzenlemeyi Onayla" if req.decision == "ONAYLANDI" else "Orijinal Halini Koru"
        ws.record_turn(f"[Karar: {label_tr}] ({active_before})", res_bundle)
        return _finish(ws)


@router.post("/api/open_article")
def post_open_article(req: OpenArticleRequest, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    with ws_locked(ws):
        madde_id = req.madde_id.strip()
        session = ws.session
        doc_info = session.doc_loader.get_article(madde_id)
        if not doc_info:
            raise HTTPException(status_code=404, detail="Madde bulunamadı.")
        clean_label = f"{doc_info.get('mevzuat_adi', '')} — {doc_info.get('madde_no', '')}".strip(" —") or madde_id
        is_cascade_item = any(q.madde_id == madde_id for q in session.cascade_queue)
        if session.primary_approved and is_cascade_item and madde_id != session.primary_madde_id:
            for idx, q_item in enumerate(session.cascade_queue):
                if q_item.madde_id == madde_id:
                    session.cascade_active_pos = idx
                    # Karar verilmiş (ONAYLANDI / ONAYLANMADI) madde yeniden açıldığında karar korunur;
                    # yalnızca henüz açılmamış (BEKLIYOR) madde "düzenleniyor" durumuna geçer.
                    if q_item.status == "BEKLIYOR":
                        q_item.status = "DUZENLENIYOR"
                    break
            decided = madde_id in session.package_decisions
            is_suggestion = q_item.status == "ONERI"  # eş madde önerisi: kullanıcı "evet" demeden taslak yazılmaz
            session.open_article(madde_id, neighbor_count=2)
            stack = session.version_stacks.get(madde_id, [])
            if not decided and len(stack) > 1 and session.active_version_index.get(madde_id, 0) == 0:
                session.active_version_index[madde_id] = len(stack) - 1
            has_adapted_draft = len(stack) > 1
            ws.pending_adaptation_madde_id = None if (has_adapted_draft or decided or is_suggestion) else madde_id
            ws.last_turn_result = _simple_result(
                ws,
                "CASCADE_ARTICLE_READY" if (has_adapted_draft or is_suggestion) else "CASCADE_ARTICLE_OPENING",
                f"{clean_label} açıldı."
                if (has_adapted_draft or is_suggestion)
                else f"{clean_label} açıldı. Üst norm değişikliğine göre uyum taslağı hazırlanıyor...",
            )
        else:
            ws.pending_adaptation_madde_id = None
            if madde_id in session.version_stacks:
                session.open_article(madde_id, neighbor_count=2)
            else:
                ws.orchestrator._ensure_article_and_context_loaded(  # noqa: SLF001
                    target_madde_id=madde_id, search_query=madde_id, top_n=5
                )
            ws.last_turn_result = _simple_result(ws, "ARTICLE_OPENED", f"{clean_label} karşılaştırma ekranında açıldı.")
        return _finish(ws)


@router.post("/api/select_document")
def post_select_document(req: SelectDocumentRequest, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    with ws_locked(ws):
        ws.pending_adaptation_madde_id = None
        full_doc = ws.session.select_document(req.mevzuat_id)
        if full_doc:
            ws.last_turn_result = _simple_result(
                ws,
                "DOCUMENT_SELECTED",
                f"'{full_doc['mevzuat_adi']}' ({full_doc['article_count']} madde) açıldı. "
                "Değiştirmek istediğiniz maddeyi listeden seçin veya komut alanına yazın.",
                with_view=False,
            )
        else:
            ws.last_turn_result = _simple_result(
                ws, "DOCUMENT_SELECTION_CLEARED", "Belge seçimi kaldırıldı.", with_view=False
            )
        return _finish(ws)


@router.post("/api/full_legislation_check")
def post_full_legislation_check(ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    with ws_locked(ws):
        report = ws.orchestrator.run_full_legislation_check()
        res_bundle = _simple_result(
            ws,
            "FULL_LEGISLATION_CHECK_COMPLETED",
            f"Bütün mevzuat kontrolü tamamlandı: {report['total_documents_scanned']} belge, "
            f"{report['total_articles_scanned']} madde ve {report['total_graph_edges_scanned']} bağlantı tarandı; "
            f"{report['approved_changes_count']} değişiklik karşılaştırıldı.",
        )
        res_bundle["metrics"] = {"total_turn_latency_ms": report.get("latency_ms", 0.0)}
        ws.last_turn_result = res_bundle
        ws.record_turn("[Bütün Mevzuat Kontrolü]", res_bundle)
        return _finish(ws)


@router.post("/api/approve_transitional_article")
def post_approve_transitional_article(
    req: TransitionalApproveRequest, ws: UserWorkspace = Depends(current_ws)
) -> Dict[str, Any]:
    # Geçici madde yalnızca var olan, değiştirilebilir bir belgeye ve onaylanmış bir değişiklik
    # paketine eklenebilir.
    if not (req.gecici_madde_text or "").strip():
        raise HTTPException(status_code=400, detail="Geçici madde metni boş olamaz.")
    doc_info = ws.session.doc_loader.doc_index.get(req.mevzuat_id)
    if not doc_info:
        raise HTTPException(status_code=404, detail="Mevzuat belgesi bulunamadı.")
    if doc_info.get("degistirilemez"):
        raise HTTPException(status_code=400, detail="Bu belge değiştirilemez olarak işaretli; geçici madde eklenemez.")
    with ws_locked(ws):
        approved_changes = [
            d for d in ws.session.package_decisions.values()
            if (d or {}).get("decision") == "ONAYLANDI" and (d or {}).get("iliski_tipi") != "GECICI_MADDE_INTIBAK"
        ]
        if not ws.session.primary_approved or not approved_changes:
            raise HTTPException(
                status_code=400, detail="Geçici madde eklemek için önce masada bir değişikliği onaylamanız gerekir."
            )
        gm_res = ws.session.approve_transitional_article(
            mevzuat_id=req.mevzuat_id,
            gecici_madde_no=req.gecici_madde_no,
            gecici_madde_text=req.gecici_madde_text,
            rationale=req.rationale or "",
        )
        # Son kontroldeki LLM incelemesi geçici maddeyi kapsamadığı için önceki sonucu yeniden kullanılır
        report = ws.orchestrator.run_full_legislation_check(reuse_final_review=True)
        res_bundle = _simple_result(ws, "TRANSITIONAL_ARTICLE_APPROVED", gm_res["message"])
        res_bundle["docx_path"] = gm_res.get("consolidated_docx_path")
        res_bundle["metrics"] = {"total_turn_latency_ms": report.get("latency_ms", 0.0)}
        ws.last_turn_result = res_bundle
        ws.record_turn(f"[Geçici Madde Onaylandı] {req.gecici_madde_no}", res_bundle)
        return _finish(ws)
