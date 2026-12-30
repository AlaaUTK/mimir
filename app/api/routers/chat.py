"""Mevzuat Sohbeti uç noktaları (sohbet listesi, soru-cevap, akışlı cevap, masaya taslak aktarma)."""
from __future__ import annotations

from datetime import datetime
import json
import queue
import threading
from typing import Any, Dict, Optional
import uuid

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse

from app.user_sessions import UserWorkspace
from app.api.deps import (
    MAX_CHATS_PER_USER,
    _finish,
    current_ws,
    gunluk_sinir,
    logger,
    registry,
    ws_locked,
)
from app.api.schemas import (
    ChatAskRequest,
    ChatStartDraftRequest,
)

router = APIRouter()


# ----------------------------------------------------------------------
# Mevzuat Sohbeti
# ----------------------------------------------------------------------
@router.get("/api/chat/conversations")
def get_chat_conversations(ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    return {"conversations": ws.list_conversations()}


@router.get("/api/chat/conversations/{conversation_id}")
def get_chat_conversation(conversation_id: str, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    conv = ws.get_conversation(conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Sohbet bulunamadı.")
    # Cevabı hâlâ hazırlanıyorsa (ör. sayfa yenilendi) istemci "cevap hazırlanıyor" gösterir
    conv["pending"] = conversation_id in ws.chats_in_progress
    return {"conversation": conv}


@router.delete("/api/chat/conversations/{conversation_id}")
def delete_chat_conversation(conversation_id: str, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    if conversation_id in ws.chats_in_progress:
        raise HTTPException(status_code=409, detail="Bu sohbette cevap hazırlanıyor; cevap gelince silebilirsiniz.")
    ws.delete_conversation(conversation_id)
    return {"conversations": ws.list_conversations()}


def _begin_chat(req: ChatAskRequest, ws: UserWorkspace) -> tuple:
    """
    Mesajı doğrular, sohbeti bulur/oluşturur ve sohbeti "cevap bekleniyor" olarak işaretler.
    Soru, cevap beklenmeden hemen sohbete (yeni sohbetse yeni dosyaya) yazılır; böylece kullanıcı
    cevap hazırlanırken başka sohbetlere geçse de soru kendi sohbetinde kalır.
    Dönüş: (mesaj, cevap için geçmiş, kaydedilmiş sohbet, bekleyen soru kimliği)
    """
    msg = (req.message or "").strip()
    if not msg:
        raise HTTPException(status_code=400, detail="Boş mesaj gönderilemez.")
    if len(msg) > 4000:
        raise HTTPException(status_code=400, detail="Mesaj çok uzun (en fazla 4000 karakter).")
    gunluk_sinir.kullan(ws.user)
    conv = ws.get_conversation(req.conversation_id) if req.conversation_id else None
    if conv is None:
        conv = ws.new_conversation(msg)
    started = ws.begin_chat(conv["conversation_id"], max_active=MAX_CHATS_PER_USER)
    if started == "limit":
        raise HTTPException(
            status_code=429,
            detail=f"Aynı anda en fazla {MAX_CHATS_PER_USER} soruya cevap üretilebilir. Lütfen cevapların bitmesini bekleyin.",
        )
    if started != "ok":
        raise HTTPException(
            status_code=409,
            detail="Bu sohbette önceki sorunuzun cevabı henüz tamamlanmadı. Cevap gelince tekrar yazın.",
        )
    history = list(conv.get("messages") or [])
    pending_id = uuid.uuid4().hex
    try:
        saved = ws.append_chat_messages(
            conv,
            [{"role": "user", "content": msg, "timestamp": datetime.now().isoformat(timespec="seconds"), "pending_id": pending_id}],
        )
    except Exception:
        ws.end_chat(conv["conversation_id"])
        raise
    return msg, history, saved, pending_id


def _finish_chat(ws: UserWorkspace, conv: Dict[str, Any], msg: str, reply: Dict[str, Any], pending_id: str) -> Dict[str, Any]:
    """Cevabı sohbetin diskteki son haline ekler (sorunun bekleme işareti kalkar), işlem geçmişine yazar."""
    saved = ws.finish_pending_question(conv["conversation_id"], pending_id, reply)
    ws.record_chat(msg, reply, saved["conversation_id"])
    return saved


@router.post("/api/chat/ask")
def post_chat_ask(req: ChatAskRequest, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    msg, history, conv, pending_id = _begin_chat(req, ws)
    try:
        # Uzun LLM çağrısı masa kilidi (ws.lock) dışında yapılır; sohbet beklerken masa kullanılabilir
        reply = ws.chat_agent_for(conv).answer(history, msg)
        saved = _finish_chat(ws, conv, msg, reply, pending_id)
    except Exception:
        ws.drop_pending_question(conv["conversation_id"], pending_id)
        raise
    finally:
        ws.end_chat(conv["conversation_id"])
    return {"conversation": saved, "conversations": ws.list_conversations()}


def _sse(event: str, data: Dict[str, Any]) -> str:
    return f"event: {event}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"


@router.post("/api/chat/ask_stream")
def post_chat_ask_stream(req: ChatAskRequest, ws: UserWorkspace = Depends(current_ws)) -> StreamingResponse:
    """
    /api/chat/ask'in akışlı (Server-Sent Events) hali. Olaylar:
      started {conversation, conversations} → soru sohbete yazıldı (yeni sohbetin kimliği burada gelir)
      status {stage, text}  → aşama bilgisi (plan / arama / dusunuyor / yaziyor)
      delta  {text}         → cevap metninin yeni gelen parçası
      done   {conversation, conversations} → doğrulanmış nihai mesaj kaydedildi
      error  {detail}
    Cevap, istemci bağlantıyı kopardığında da arka planda tamamlanıp sohbete kaydedilir.
    """
    msg, history, conv, pending_id = _begin_chat(req, ws)
    events: "queue.Queue[Optional[tuple]]" = queue.Queue()
    events.put(("started", {"conversation": conv, "conversations": ws.list_conversations()}))

    def worker() -> None:
        try:
            reply = ws.chat_agent_for(conv).answer(
                history, msg, emit=lambda kind, data: events.put((kind, data))
            )
            saved = _finish_chat(ws, conv, msg, reply, pending_id)
            # Liste "bekliyor" işareti kalkmış hâliyle gönderilsin diye sohbet önce serbest bırakılır
            ws.end_chat(conv["conversation_id"])
            events.put(("done", {"conversation": saved, "conversations": ws.list_conversations()}))
        except Exception:  # noqa: BLE001
            logger.exception("Sohbet cevabı üretilemedi")
            ws.drop_pending_question(conv["conversation_id"], pending_id)
            # İç hata ayrıntısı (servis adresi vb.) kullanıcıya gönderilmez, günlüğe yazılır
            events.put(("error", {"detail": "Cevap üretilemedi. Yapay zekâ servisi şu an yanıt vermiyor olabilir; biraz sonra tekrar deneyin."}))
        finally:
            ws.end_chat(conv["conversation_id"])
            events.put(None)

    threading.Thread(target=worker, name="chat-stream", daemon=True).start()

    def stream():
        yield _sse("status", {"stage": "basladi", "text": "Mesaj alındı"})
        while True:
            try:
                item = events.get(timeout=15)
            except queue.Empty:
                yield ": canli\n\n"  # bağlantıyı açık tutan SSE yorumu
                continue
            if item is None:
                break
            yield _sse(*item)

    return StreamingResponse(
        stream(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )


@router.post("/api/chat/start_draft")
def post_chat_start_draft(req: ChatStartDraftRequest, ws: UserWorkspace = Depends(current_ws)) -> Dict[str, Any]:
    """Sohbetteki değişiklik önerisini yeni kimlikli bir projede dener."""
    conv = ws.get_conversation(req.conversation_id)
    if not conv:
        raise HTTPException(status_code=404, detail="Sohbet bulunamadı.")
    msgs = conv.get("messages") or []
    if req.message_index < 0 or req.message_index >= len(msgs):
        raise HTTPException(status_code=400, detail="Geçersiz mesaj.")
    proposal = msgs[req.message_index].get("proposal")
    if not proposal:
        raise HTTPException(status_code=400, detail="Bu mesajda masada denenecek bir değişiklik önerisi yok.")
    madde_id = proposal["madde_id"]
    kutuphane = registry.kutuphane_al(ws.user, conv.get("kutuphane"))
    if not kutuphane.doc_loader.get_article(madde_id):
        raise HTTPException(status_code=404, detail="Önerideki madde külliyatta bulunamadı.")
    talimat = proposal["talimat"]
    with ws_locked(ws):
        previous_project_id = ws.current_project_id
        # Her deneme yeni kimlikli bir projedir; açık proje kendi klasöründe saklı kalır
        project = ws.new_project(
            origin=f"Sohbetten: {conv.get('title', '')[:50]}", conversation_id=req.conversation_id,
            kutuphane=kutuphane.id,
        )
        try:
            ws.session.select_document(proposal.get("mevzuat_id") or None)
            ws.orchestrator._ensure_article_and_context_loaded(  # noqa: SLF001
                target_madde_id=madde_id, search_query=talimat, top_n=5
            )
            res = ws.orchestrator.process_turn(talimat)
        except Exception:
            # İlk taslak yazılamadıysa (ör. LLM geçersiz yanıt) boş proje bırakılmaz; önceki proje geri gelir
            ws.discard_new_project(project["project_id"], previous_project_id)
            raise
        ws.last_turn_result = res
        ws.record_turn(f"[Sohbetten] {talimat}", res)
        state = _finish(ws)
    # Öneri durumu, sohbetin diskteki SON haline yazılır (masa çalışırken eklenen mesajlar korunur)
    updated = ws.update_chat_message(
        req.conversation_id,
        req.message_index,
        {
            "status": "MASADA_ACILDI",
            "project_id": project["project_id"],
            "masa_sonucu": res.get("turn_action"),  # ör. DRAFT_UPDATED veya RED_WALL_BLOCKED
        },
    )
    return {"state": state, "conversation": updated or conv}
