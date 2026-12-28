"""Etkileşimli son kontrol uç noktaları: bulgular üzerinde not, yeniden düzenleme ve "kalsın" işlemleri."""
from __future__ import annotations

import time
from typing import Any, Dict

from fastapi import APIRouter, Depends, HTTPException

from src.library.profil import kisalt
from app.user_sessions import UserWorkspace
from app.api.deps import (
    _finish,
    _simple_result,
    current_ws,
    ws_locked,
)
from app.api.schemas import (
    ReviewEditRequest,
    ReviewDecisionRequest,
    ReviewNoteRequest,
    ReviewBatchRequest,
    ReviewKeepRequest,
)

router = APIRouter()


# ----------------------------------------------------------------------
# Etkileşimli son kontrol: bulgular üzerinde işlem (pakete not, yeniden düzenleme, kalsın)
# ----------------------------------------------------------------------


@router.post("/api/review_edit")
def post_review_edit(req: ReviewEditRequest, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    """
    Son kontrolde "Maddeyi düzenle" / "Değiştir": proje onay aşamasına döner, yalnızca bu madde LLM'e
    yeniden gönderilir. Taslak gelince kullanıcı onaylar (ikinci değişiklik kaydedilir) ya da reddeder
    (ilk değişiklik / yürürlükteki metin kalır).
    """
    madde_id = req.madde_id.strip()
    t_start = time.perf_counter()
    # Toplu düzenlemede bu maddenin taslağı arka planda yazılıyorsa (kilidi tutmadan) bitmesi beklenir
    deadline = time.time() + REVIEW_PREFETCH_WAIT_SEC
    while madde_id in ws.review_prefetching and time.time() < deadline:
        time.sleep(0.3)
    with ws_locked(ws):
        session = ws.session
        if not (session.review_edit and session.review_edit.get("madde_id") == madde_id):
            session.start_review_edit(madde_id, req.gerekce, req.kaynak)
            cached = session.review_prefetch.pop(madde_id, None)
            if cached and not (req.talimat or "").strip() and cached.get("base_text", "").strip() == session.get_current_version(madde_id).draft_text.strip():
                # Arka planda önceden yazılmış taslak: LLM'i beklemeden açılır
                prep = ws.orchestrator.prepare_review_edit_inputs()
                draft_out, report = ws.orchestrator.review_from_cache(cached)
                prep["duzeltme"] = cached.get("duzeltme")
                res = ws.orchestrator.finalize_review_draft(prep, draft_out, report)
                res["status_message"] = res["status_message"].replace(
                    "yeni taslak hazırlandı.", "taslak arka planda hazırlanmıştı.", 1
                )
                res["metrics"] = {"total_turn_latency_ms": round((time.perf_counter() - t_start) * 1000)}
                ws.pending_adaptation_madde_id = None
                ws.last_turn_result = res
                t_art = prep.get("target_art") or {}
                ws.record_turn(f"[Son Kontrol Düzeltmesi (hazır)] {t_art.get('mevzuat_adi', '')} {t_art.get('madde_no', '')}", res)
                return _finish(ws)
        prep = ws.orchestrator.prepare_review_edit_inputs(user_note=req.talimat)
        ws.pending_adaptation_madde_id = None
        ws.review_drafting = True
        epoch = ws.session_epoch

    try:
        draft_out, report = ws.orchestrator.run_review_draft(prep)  # uzun çağrı kilit dışında
    except Exception:
        with ws.lock:
            ws.review_drafting = False
            if ws.session_epoch == epoch and session.review_edit and not session.review_edit.get("draft_ready"):
                # Taslak yazılamadı: düzeltme açılmadan önceki duruma dönülür ("Kalsın" sayılmaz)
                session.finish_review_edit(False, remember_keep=False)
                ws.autosave()
        raise
    with ws.lock:
        ws.review_drafting = False
        if ws.session_epoch != epoch or not session.review_edit:
            return ws.build_client_state()  # bu sırada başka bir proje açıldı
        res = ws.orchestrator.finalize_review_draft(prep, draft_out, report)
        res["metrics"] = {"total_turn_latency_ms": round((time.perf_counter() - t_start) * 1000)}
        ws.last_turn_result = res
        t_art = prep.get("target_art") or {}
        ws.record_turn(f"[Son Kontrol Düzeltmesi] {t_art.get('mevzuat_adi', '')} {t_art.get('madde_no', '')}", res)
        return _finish(ws)


REVIEW_PREFETCH_WAIT_SEC = 300


@router.post("/api/review_prefetch")
def post_review_prefetch(ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    """
    Toplu düzenleme: kullanıcı ekrandaki maddeye karar verirken sıradaki maddenin düzeltme taslağı arka
    planda önceden yazılır (her çağrıda bir madde). Madde açılınca taslak beklemeden gösterilir. Önceden
    yazım oturumu değiştirmez; madde açılırken metni değişmişse taslak atılır ve yeniden yazılır.
    """
    with ws_locked(ws):
        s = ws.session
        active = (s.review_edit or {}).get("madde_id")
        # Açık düzeltme yokken sıranın ilk maddesini ön plan (review_edit) açar; arka plan bir sonrakine geçer
        candidates = s.review_queue if s.review_edit else s.review_queue[1:]
        target = next(
            (q for q in candidates
             if q["madde_id"] not in s.review_prefetch and q["madde_id"] not in ws.review_prefetching
             and q["madde_id"] != active),
            None,
        )
        if target is None:
            return ws.build_client_state()
        prep = ws.orchestrator.prepare_review_edit_inputs(target=target)
        mid = target["madde_id"]
        ws.review_prefetching.add(mid)
        epoch = ws.session_epoch

    try:
        draft_out, report = ws.orchestrator.run_review_draft(prep)  # uzun çağrı kilit dışında
    except Exception:
        with ws.lock:
            ws.review_prefetching.discard(mid)
        raise
    with ws.lock:
        ws.review_prefetching.discard(mid)
        if ws.session_epoch == epoch and any(q["madde_id"] == mid for q in ws.session.review_queue):
            ws.session.review_prefetch[mid] = ws.orchestrator.review_cache_entry(prep, draft_out, report)
            ws.autosave()
        return ws.build_client_state()


@router.post("/api/review_decision")
def post_review_decision(req: ReviewDecisionRequest, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    """Son kontrol düzeltmesinin sonucu: onay → ikinci değişiklik kaydedilir; ret → önceki hâli kalır."""
    with ws_locked(ws):
        if ws.review_drafting:
            raise HTTPException(status_code=409, detail="Düzeltme taslağı hâlâ hazırlanıyor; biraz bekleyin.")
        res = ws.session.finish_review_edit(req.accept)
        art = ws.session.doc_loader.get_article(res["madde_id"]) or {}
        label = kisalt(f"{art.get('mevzuat_adi', '')} — {art.get('madde_no', '')}", ws.session.doc_loader)
        if req.accept:
            msg = f"{label}: son kontrol düzeltmesi onaylandı ve pakete yazıldı."
            kids = res["added_children"]
            if kids:
                msg += (
                    f" Bu maddeye bağlı {len(kids)} madde listeye eklendi: "
                    + ", ".join(kisalt(f"{c.mevzuat_adi} {c.madde_no}", ws.session.doc_loader) for c in kids)
                    + "."
                )
            elif ws.session.full_check_stale:
                msg += " Düzenlemeleri bitirince 'Son kontrolü yenile' ile raporu güncelleyin."
        else:
            msg = f"{label}: düzeltme taslağı onaylanmadı; maddenin önceki hâli korundu."
        ws.last_turn_result = _simple_result(ws, "REVIEW_ACCEPTED" if req.accept else "REVIEW_REJECTED", msg, with_view=False)
        ws.record_turn(f"[Son Kontrol Düzeltmesi {'Onay' if req.accept else 'Ret'}] {label}", ws.last_turn_result)
        return _finish(ws)


@router.post("/api/review_note")
def post_review_note(req: ReviewNoteRequest, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    """"Değişiklik paketine ekle": bulgu, maddeyi değiştirmeden Word çıktısına not olarak düşer (ya da çıkarılır)."""
    with ws_locked(ws):
        if req.remove:
            ws.session.remove_review_note(req.anahtar)
            msg = "Not değişiklik paketinden çıkarıldı."
        else:
            added = ws.session.add_review_note(req.model_dump())
            msg = "Bulgu değişiklik paketine not olarak eklendi; Word çıktısında yer alacak." if added else "Bu bulgu zaten pakette."
        ws.last_turn_result = _simple_result(ws, "REVIEW_NOTE", msg, with_view=False)
        return _finish(ws)


@router.post("/api/review_batch")
def post_review_batch(req: ReviewBatchRequest, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    """
    "Tümünü düzenle": maddeler sıraya alınır (boş liste sırayı iptal eder). Maddeler istemci tarafından
    /api/review_edit ile sırayla açılır; her biri için kullanıcı ayrı karar verir.
    """
    with ws_locked(ws):
        queued = ws.session.set_review_queue([it.model_dump() for it in req.items])
        if req.items and not queued:
            raise HTTPException(status_code=400, detail="Düzenlenecek madde kalmadı (hepsi değiştirilemez ya da 'Kalsın' denmiş).")
        msg = (
            f"{len(queued)} madde sırayla yeniden yazılacak; her biri için ayrı karar vereceksiniz."
            if queued else "Toplu düzenleme iptal edildi; kalan maddeler değiştirilmedi."
        )
        ws.last_turn_result = _simple_result(ws, "REVIEW_BATCH", msg, with_view=False)
        return _finish(ws)


@router.post("/api/review_keep")
def post_review_keep(req: ReviewKeepRequest, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    """Son kontrolde gösterilen madde için "Kalsın": madde değişmez, sonraki kontrollerde tekrar önerilmez."""
    with ws_locked(ws):
        if req.undo:
            ws.session.unkeep_review_article(req.madde_id.strip())
            msg = "'Kalsın' kararı geri alındı."
        else:
            ws.session.keep_review_article(req.madde_id.strip(), req.etiket, req.gerekce)
            msg = f"{req.etiket or req.madde_id}: değiştirilmeyecek, yürürlükteki metni kalacak."
        ws.last_turn_result = _simple_result(ws, "REVIEW_KEPT", msg, with_view=False)
        return _finish(ws)
