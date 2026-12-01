"""Additive Groq copilot endpoints. Legacy /assistant contracts stay untouched."""
import asyncio
from contextlib import asynccontextmanager
from typing import Literal

import httpx
from fastapi import APIRouter, File, HTTPException, Request, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, ConfigDict, Field

from app.assistant.copilot_context import CopilotContext, Timeframe
from app.assistant.copilot_policy import redact
from app.assistant.copilot_provider import CopilotError, GroqCopilotProvider
from app.assistant.gemini_provider import GeminiCopilotProvider
from app.assistant.copilot_service import run_chat
from app.assistant.copilot_settings import load_settings
from app.assistant.copilot_orders import PaperOrderReviews, OrderReviewError

router = APIRouter()
ORIGINS = {"http://127.0.0.1:3000", "http://localhost:3000"}


class ChatRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    message: str = Field(min_length=1, max_length=3000)
    session_id: str | None = Field(default=None, pattern=r"^[a-f0-9]{16,32}$")
    symbol: str | None = Field(default=None, max_length=24, pattern=r"^[A-Za-z0-9&_.-]+$")
    timeframe: Timeframe = "day"
    page: Literal["/", "/stock", "/screener", "/paper-trading", "/news", "/audit", "/backtest", "/monitoring", "/settings"] = "/"
    include_paper: bool = False
    allow_paper_orders: bool = False


class SpeechRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    text: str = Field(min_length=1, max_length=1800)


class ReviewAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    session_id: str = Field(pattern=r"^[a-f0-9]{16,32}$")


def order_reviews(request):
    if not hasattr(request.app.state, "copilot_orders"):
        request.app.state.copilot_orders = PaperOrderReviews()
    return request.app.state.copilot_orders


@router.post("/orders/{ident}/confirm")
async def confirm_order(ident: str, body: ReviewAction, request: Request):
    trusted_origin(request)
    if request.headers.get("x-tradox-order-review") != "confirm":
        raise HTTPException(403, "Use the paper-order review confirmation button.")
    try:
        result = await order_reviews(request).act(ident, body.session_id, True)
        bridge = getattr(request.app.state, "copilot_live_sessions", {}).get(body.session_id)
        if bridge:
            try:
                await asyncio.wait_for(bridge.notify_receipt(result), 2)
            except Exception:
                pass  # Execution succeeded independently of voice acknowledgement.
        return result
    except OrderReviewError as exc:
        raise HTTPException(409, str(exc)) from None


@router.post("/orders/{ident}/cancel")
async def cancel_order(ident: str, body: ReviewAction, request: Request):
    trusted_origin(request)
    try:
        result = await order_reviews(request).act(ident, body.session_id, False)
        bridge = getattr(request.app.state, "copilot_live_sessions", {}).get(body.session_id)
        if bridge:
            try:
                await asyncio.wait_for(bridge.notify_receipt(result), 2)
            except Exception:
                pass
        return result
    except OrderReviewError as exc:
        raise HTTPException(409, str(exc)) from None


def trusted_origin(request):
    origin = request.headers.get("origin")
    if origin and origin not in ORIGINS:
        raise HTTPException(403, "This assistant endpoint is restricted to the local Tradox frontend.")


@asynccontextmanager
async def operation(request: Request):
    trusted_origin(request)
    settings = load_settings()
    if not settings.configured:
        raise HTTPException(503, "Add COPILOT_GEMINI_API_KEY or GROQ_API_KEY to the project .env to enable Tradox Copilot.")
    # Per-app rather than global loop-bound state; does not queue an unbounded backlog.
    if not hasattr(request.app.state, "copilot_slots"):
        request.app.state.copilot_slots = asyncio.Semaphore(3)
    slots = request.app.state.copilot_slots
    try:
        await asyncio.wait_for(slots.acquire(), timeout=.1)
    except asyncio.TimeoutError:
        raise HTTPException(429, "Copilot is busy. Try again in a moment.") from None
    try:
        async with asyncio.timeout(90):
            async with httpx.AsyncClient(timeout=httpx.Timeout(25, connect=8), follow_redirects=False) as client:
                provider = GeminiCopilotProvider if settings.provider == "gemini" else GroqCopilotProvider
                yield provider(settings, client)
    except CopilotError as exc:
        raise HTTPException(exc.status, exc.message) from None
    except asyncio.TimeoutError:
        raise HTTPException(504, "The assistant request timed out. Please try a narrower question.") from None
    finally:
        slots.release()


@router.get("/status")
def status():
    settings = load_settings()
    return {"configured": settings.configured, "provider": settings.provider, "read_only": True,
            "paper_orders": "review_and_confirm", "live_trading": False,
            "chat_model": settings.chat_model, "voice": settings.voice, "voice_gender": "male",
            "live_voice": settings.configured and settings.provider == "gemini", "live_model": settings.live_model,
            "max_recording_seconds": 30, "max_speech_characters": 1800,
            "setup": None if settings.configured else "Set COPILOT_GEMINI_API_KEY or GROQ_API_KEY in the project .env. Never expose a key in frontend variables."}


@router.post("/chat")
async def chat(body: ChatRequest, request: Request):
    if not body.message.strip():
        raise HTTPException(422, "Enter a question first.")
    async with operation(request) as provider:
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=request.app),
                                     base_url="http://tradox.internal", timeout=20) as data:
            return await run_chat(provider, CopilotContext(data,
                include_paper=body.include_paper or body.allow_paper_orders,
                allow_orders=body.allow_paper_orders, orders=order_reviews(request)), body)


@router.post("/voice/transcribe")
async def transcribe(request: Request, audio: UploadFile = File(...)):
    async with operation(request) as provider:
        mime = (audio.content_type or "").split(";")[0].lower()
        extensions = {"audio/webm": "webm", "audio/ogg": "ogg", "audio/wav": "wav",
            "audio/x-wav": "wav", "audio/mp4": "m4a", "audio/mpeg": "mp3", "audio/flac": "flac"}
        if mime not in extensions:
            raise HTTPException(415, "Record in WebM, Ogg, WAV, MP3, M4A or FLAC format.")
        data = await audio.read(6_000_001)
        if len(data) > 6_000_000:
            raise HTTPException(413, "Recording too large. Keep it under 30 seconds.")
        if not data:
            raise HTTPException(422, "The recording is empty.")
        text = redact(await provider.transcribe(data, "recording." + extensions[mime], mime))
        return {"text": text, "review_before_send": True}


@router.post("/voice/speak")
async def speak(body: SpeechRequest, request: Request):
    async with operation(request) as provider:
        audio = await provider.speak(body.text)
        return Response(content=audio, media_type="audio/wav",
                        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


from app.assistant.copilot_live import live_voice
router.add_api_websocket_route("/voice/live", live_voice)
