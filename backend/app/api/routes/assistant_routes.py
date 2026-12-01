from fastapi import (
    APIRouter,
    File,
    HTTPException,
    UploadFile,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import Response
from pydantic import BaseModel

from app.assistant.alerts_bus import alerts_bus
from app.assistant.confirmations import confirmation_manager
from app.assistant.multimodal import multimodal_service
from app.assistant.ollama_client import ollama_client
from app.assistant.orchestrator import assistant_orchestrator
from app.assistant.personalization import personalization
from app.assistant.rag_indexer import rag_indexer
from app.assistant.rag_store import rag_store
from app.assistant.storage import assistant_storage
from app.assistant.voice import voice_service
from app.assistant.wake_word import wake_word_detector

router = APIRouter()


class ChatRequest(BaseModel):
    session_id: str | None = None
    message: str
    model: str | None = None


@router.get("/health")
async def health():
    return ollama_client.health()


@router.post("/chat")
async def chat(req: ChatRequest):
    if not req.message.strip():
        raise HTTPException(400, "empty message")
    return assistant_orchestrator.chat(req.session_id, req.message, model=req.model)


@router.post("/session/new")
async def new_session(title: str = ""):
    return {"session_id": assistant_orchestrator.new_session(title=title)}


@router.get("/sessions")
async def list_sessions(limit: int = 20):
    conn = assistant_storage.get_conn()
    rows = conn.execute(
        "SELECT session_id, title, created_at, updated_at FROM sessions ORDER BY updated_at DESC LIMIT ?",
        (limit,),
    ).fetchall()
    conn.close()
    return {"sessions": [dict(r) for r in rows]}


@router.get("/sessions/{session_id}/messages")
async def get_messages(session_id: str, limit: int = 100):
    conn = assistant_storage.get_conn()
    rows = conn.execute(
        "SELECT role, content, tool_name, latency_ms, created_at FROM messages WHERE session_id=? ORDER BY id ASC LIMIT ?",
        (session_id, limit),
    ).fetchall()
    conn.close()
    return {"messages": [dict(r) for r in rows]}


@router.post("/voice/transcribe")
async def voice_transcribe(audio: UploadFile = File(...)):
    data = await audio.read()
    return voice_service.transcribe(data)


@router.post("/voice/speak")
async def voice_speak(text: str):
    if not text.strip():
        raise HTTPException(400, "empty text")
    wav = voice_service.synthesize(text[:800])
    if not wav:
        raise HTTPException(500, "synthesis failed")
    return Response(content=wav, media_type="audio/wav")


@router.get("/rag/stats")
async def rag_stats():
    return {"counts": rag_store.count()}


@router.post("/rag/reindex")
async def rag_reindex():
    return rag_indexer.run_once()


@router.get("/rag/search")
async def rag_search(q: str, k: int = 5):
    return {"query": q, "hits": rag_store.search(q, k=k)}


@router.post("/image/analyze")
async def image_analyze(image: UploadFile = File(...), prompt: str = ""):
    data = await image.read()
    if not data:
        raise HTTPException(400, "empty image")
    return multimodal_service.analyze_image(data, user_prompt=prompt)


@router.post("/pdf/analyze")
async def pdf_analyze(pdf: UploadFile = File(...), prompt: str = ""):
    data = await pdf.read()
    if not data:
        raise HTTPException(400, "empty pdf")
    return multimodal_service.summarize_pdf(data, user_prompt=prompt)


@router.get("/confirmations/pending")
async def confirmations_pending(session_id: str | None = None):
    return {"pending": confirmation_manager.list_pending(session_id=session_id)}


@router.post("/confirmations/{cid}/approve")
async def confirmations_approve(cid: str):
    return confirmation_manager.approve(cid)


@router.post("/confirmations/{cid}/reject")
async def confirmations_reject(cid: str):
    return confirmation_manager.reject(cid)


@router.get("/settings")
async def get_settings():
    from app.core.config import load_yaml_config

    cfg = load_yaml_config("assistant_config.yaml")
    return {
        "read_only": cfg["safety"]["read_only_default"],
        "default_model": cfg["assistant"]["default_model"],
        "cloud_model": cfg["cloud_router"]["model"],
        "cloud_enabled": cfg["cloud_router"]["enabled"],
    }


@router.post("/settings/read-only")
async def toggle_read_only(enabled: bool):
    """Runtime toggle — persists to yaml."""
    from pathlib import Path

    import yaml

    p = Path("D:/tradox/configs/assistant_config.yaml")
    cfg = yaml.safe_load(p.read_text())
    cfg["safety"]["read_only_default"] = bool(enabled)
    p.write_text(yaml.safe_dump(cfg, sort_keys=False))
    # reload orchestrator flag
    from app.assistant.orchestrator import assistant_orchestrator

    assistant_orchestrator.read_only = bool(enabled)
    return {"read_only": enabled}


# ─── Alerts ───
@router.get("/alerts")
async def alerts_list(limit: int = 30, only_undismissed: bool = True):
    return {
        "alerts": alerts_bus.list_recent(limit=limit, only_undismissed=only_undismissed)
    }


@router.post("/alerts/{alert_id}/dismiss")
async def alerts_dismiss(alert_id: int):
    return {"dismissed": alerts_bus.dismiss(alert_id)}


@router.post("/alerts/dismiss-all")
async def alerts_dismiss_all():
    return {"dismissed_count": alerts_bus.dismiss_all()}


# ─── Personalization ───
@router.get("/prefs")
async def prefs_get():
    return personalization.load()


@router.post("/prefs")
async def prefs_update(patch: dict):
    return personalization.update(patch)


@router.post("/prefs/watchlist/add")
async def prefs_watchlist_add(symbol: str):
    return personalization.watchlist_add(symbol)


@router.post("/prefs/watchlist/remove")
async def prefs_watchlist_remove(symbol: str):
    return personalization.watchlist_remove(symbol)


# ─── Wake Word (WebSocket) ───
@router.websocket("/ws/wake")
async def ws_wake(websocket: WebSocket):
    from app.core.logger import setup_logger

    log = setup_logger("wake_ws")
    try:
        await websocket.accept()
        log.info("wake WS accepted")
        wake_word_detector.reset()
    except Exception as e:
        log.error(f"wake WS accept failed: {e}", exc_info=True)
        return

    import numpy as np

    frame_count = 0
    max_score = 0.0
    try:
        while True:
            data = await websocket.receive_bytes()
            if not data:
                continue
            try:
                arr = np.frombuffer(data, dtype=np.int16)
                if arr.size == 0:
                    continue
                res = wake_word_detector.process_frame(arr)
                frame_count += 1
                score = res.get("score", 0)
                if score > max_score:
                    max_score = score
                if frame_count % 50 == 0:
                    log.info(
                        f"wake frames={frame_count} last={score:.3f} max={max_score:.3f}"
                    )
                await websocket.send_json(res)
            except Exception as e:
                log.error(f"frame err: {e}", exc_info=True)
                try:
                    await websocket.send_json({"error": str(e)})
                except Exception:
                    break
    except WebSocketDisconnect:
        log.info(f"wake WS disconnected. frames={frame_count} max_score={max_score}")
    except Exception as e:
        log.error(f"wake WS error: {e}", exc_info=True)
