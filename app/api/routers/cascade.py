"""Bağlı madde uç noktaları: domino uyum taslağı, hızlı ön eleme ve eş madde önerileri."""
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
    OpenArticleRequest,
    PeerDecisionRequest,
)

router = APIRouter()


# ----------------------------------------------------------------------
# Bağlı maddeler (domino) ve eş maddeler
# ----------------------------------------------------------------------
@router.post("/api/adapt_cascade_article")
def post_adapt_cascade_article(req: OpenArticleRequest, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    madde_id = req.madde_id.strip()
    t_start = time.perf_counter()
    with ws_locked(ws):
        if madde_id in ws.session.package_decisions:
            return ws.build_client_state()  # karar verilmiş maddeye öneri üretilmez
        q_item = ws.session._queue_item(madde_id)  # noqa: SLF001
        if q_item is not None and q_item.status == "ONERI":
            return ws.build_client_state()  # eş madde önerisi: kullanıcı "evet" demeden taslak yazılmaz
        prep = ws.orchestrator.prepare_cascade_adaptation_inputs(cascade_target_id=madde_id, switch_active=False)
        if prep["already_has_draft"]:
            if ws.pending_adaptation_madde_id == madde_id:
                ws.pending_adaptation_madde_id = None
            return ws.build_client_state()
        ws.adapting_cascade_ids.add(madde_id)
        epoch = ws.session_epoch

    draft_out = None
    cascade_report = None
    try:
        # Uzun LLM çağrısı kilit dışında yapılır; kullanıcı bu sırada ekranı kullanmaya devam edebilir
        # Taslak kaydedilmeden önce üst norm denetiminden geçer; engellenirse bir kez düzeltilir
        draft_out, cascade_report = ws.orchestrator.run_cascade_draft(prep)
    finally:
        with ws.lock:
            ws.adapting_cascade_ids.discard(madde_id)
            if ws.pending_adaptation_madde_id == madde_id:
                ws.pending_adaptation_madde_id = None

    with ws.lock:
        if ws.session_epoch != epoch:
            # LLM çağrısı sürerken çalışma alanı sıfırlandı / başka bir çalışma yüklendi:
            # eski oturuma ait taslak yeni oturuma yazılmaz.
            return ws.build_client_state()
        if madde_id in ws.session.package_decisions:
            # Kullanıcı öneri beklenirken bu madde için karar verdi (ör. orijinal metni korudu): sonuç yok sayılır
            return ws.build_client_state()
        res = ws.orchestrator.finalize_cascade_adaptation(
            prep, draft_out, t_start, conflict_report=cascade_report
        )
        ws.last_turn_result = res
        t_art = prep.get("target_art") or {}
        t_label = f"{t_art.get('mevzuat_adi', '')} — {t_art.get('madde_no', madde_id)}".strip(" —")
        ws.record_turn(f"[Alt Madde Uyum Taslağı Üretildi] {t_label}", res)
        return _finish(ws)


@router.post("/api/triage_cascade")
def post_triage_cascade(ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    """
    Hızlı ön eleme: bekleyen bütün bağlı maddeler için TEK, kısa bir LLM çağrısıyla
    "değişiklik gerekiyor mu?" kararı alınır. Gerekmeyenlerin orijinal metni otomatik korunur;
    gerekenler için istemci tam uyum taslağını (/api/adapt_cascade_article) ister.
    """
    with ws_locked(ws):
        if ws.triage_running or not ws.session.primary_approved:
            return ws.build_client_state()
        prep = ws.orchestrator.prepare_triage_inputs()
        if not prep["items"]:
            return ws.build_client_state()
        ws.triage_running = True
        epoch = ws.session_epoch

    t_start = time.perf_counter()
    try:
        results = ws.orchestrator.run_triage(prep)  # uzun çağrı kilit dışında
    finally:
        with ws.lock:
            ws.triage_running = False

    with ws.lock:
        if ws.session_epoch != epoch:
            return ws.build_client_state()  # bu sırada başka bir proje açıldı
        applied = ws.session.apply_triage_results(results)
        n_keep, n_need = len(applied["auto_kept"]), len(applied["needed"])
        labels = {it["madde_id"]: kisalt(it["etiket"], ws.session.doc_loader) for it in prep["items"]}
        parts = []
        if n_need:
            parts.append(f"{n_need} maddede değişiklik gerekiyor; uyum taslakları hazırlanıyor")
        if n_keep:
            parts.append(
                f"{n_keep} maddede değişiklik gerekmiyor, orijinal metin korundu ("
                + ", ".join(labels.get(m, m) for m in applied["auto_kept"])
                + ")"
            )
        if parts:
            ms = round((time.perf_counter() - t_start) * 1000)
            ws.last_turn_result = _simple_result(ws, "CASCADE_TRIAGED", "Ön değerlendirme: " + "; ".join(parts) + ".")
            ws.last_turn_result["metrics"] = {"total_turn_latency_ms": ms}
            ws.record_turn(f"[Domino Ön Eleme] {n_need} gerekli, {n_keep} gereksiz", ws.last_turn_result)
        return _finish(ws)


@router.post("/api/peer_search")
def post_peer_search(ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    """
    Eş madde taraması: ana madde onaylandıktan sonra, ona atıf yapmayan ama aynı değişikliği alması
    gerekebilecek maddeler aranır (aday toplama + tek LLM elemesi). Taslak yazılmaz; öneriler
    kullanıcıya "bunu da değiştirmek ister misiniz?" diye sorulur.
    """
    with ws_locked(ws):
        if ws.peer_search_running:
            return ws.build_client_state()
        prep = ws.orchestrator.prepare_peer_search()
        if prep is None:
            return ws.build_client_state()
        ws.peer_search_running = True
        epoch = ws.session_epoch

    try:
        result = ws.orchestrator.run_peer_search(prep)  # uzun çağrı kilit dışında
    finally:
        with ws.lock:
            ws.peer_search_running = False

    with ws.lock:
        if ws.session_epoch != epoch:
            return ws.build_client_state()  # bu sırada başka bir proje açıldı
        added = ws.session.add_peer_suggestions(result["suggestions"])
        if added:
            labels = ", ".join(kisalt(f"{i.mevzuat_adi} {i.madde_no}", ws.session.doc_loader) for i in added)
            msg = (
                f"Aynı değişikliğin uygulanması gerekebilecek {len(added)} madde bulundu ({labels}). "
                "Her biri için değiştirmek isteyip istemediğinizi seçin."
            )
        else:
            msg = "Aynı değişikliği alması gereken başka madde bulunmadı; bağlı maddelere geçildi."
        ws.last_turn_result = _simple_result(ws, "PEER_SEARCHED", msg)
        ws.last_turn_result["metrics"] = {"total_turn_latency_ms": result["elapsed_ms"]}
        ws.record_turn(f"[Eş Madde Taraması] {len(result['candidates'])} aday, {len(added)} öneri", ws.last_turn_result)
        return _finish(ws)


@router.post("/api/peer_decision")
def post_peer_decision(req: PeerDecisionRequest, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    """Eş madde önerisine cevap: evet → taslak hazırlanır; hayır → madde değişmeden kalır."""
    with ws_locked(ws):
        try:
            res = ws.session.decide_peer(req.madde_id.strip(), req.accept)
        except ValueError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        item = res["item"]
        label = kisalt(f"{item.mevzuat_adi} — {item.madde_no}", ws.session.doc_loader)
        ws.pending_adaptation_madde_id = res["needs_adaptation_for"]
        if req.accept:
            msg = f"{label}: ana maddeyle aynı değişikliği uygulayan taslak hazırlanıyor..."
        else:
            msg = f"{label} değiştirilmeyecek; yürürlükteki metni korundu."
            if res["phase_finished"]:
                msg += " Eş maddelerin hepsine karar verildi; onaylanan maddelerin bağlı maddeleri listelendi."
        ws.last_turn_result = _simple_result(ws, "PEER_ACCEPTED" if req.accept else "PEER_DECLINED", msg)
        ws.record_turn(f"[Eş Madde {'Kabul' if req.accept else 'Red'}] {label}", ws.last_turn_result)
        return _finish(ws)


@router.post("/api/cascade_force_adapt")
def post_cascade_force_adapt(req: OpenArticleRequest, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    """Ön elemede "değişiklik gerekmiyor" denip orijinali korunan madde için yine de uyum taslağı istenir."""
    with ws_locked(ws):
        madde_id = req.madde_id.strip()
        item = ws.session.reopen_auto_kept(madde_id)
        if item is None:
            raise HTTPException(status_code=404, detail="Madde bağlı maddeler listesinde yok.")
        ws.pending_adaptation_madde_id = madde_id
        ws.last_turn_result = _simple_result(
            ws,
            "CASCADE_ARTICLE_OPENING",
            f"{item.mevzuat_adi} — {item.madde_no} için uyum taslağı hazırlanıyor...",
        )
        return _finish(ws)
