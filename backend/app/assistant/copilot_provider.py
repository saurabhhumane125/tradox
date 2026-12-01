"""Async Groq HTTP adapter. No new SDK, local model, or provider-body logging."""
import asyncio
import io
import wave

import httpx

from app.assistant.copilot_policy import speech_chunks
from app.assistant.copilot_settings import CopilotSettings

BASE = "https://api.groq.com/openai/v1"


class CopilotError(Exception):
    def __init__(self, message: str, status: int = 503):
        super().__init__(message)
        self.message, self.status = message, status


def check_response(response: httpx.Response) -> None:
    code = response.status_code
    if 200 <= code < 300:
        return
    if code == 401:
        raise CopilotError("Groq rejected the backend API key. Check GROQ_API_KEY.")
    # Only inspect known provider codes; never expose raw error text or headers.
    try:
        error = response.json().get("error", {})
        error_code = error.get("code") if isinstance(error, dict) else None
    except (ValueError, AttributeError):
        error_code = None
    if error_code == "model_terms_required":
        raise CopilotError("Groq requires Orpheus speech terms acceptance for the organization that owns this API key. Select that organization in Groq Console and accept the model terms.")
    if error_code == "model_not_found":
        raise CopilotError("The configured Groq chat model is unavailable to this key. Check GROQ_CHAT_MODEL and the models available in your Groq project.")
    if code in (400, 403, 404):
        raise CopilotError("Groq could not use this model. Check model access and any required model terms in Groq Console.")
    if code == 429:
        raise CopilotError("Groq is rate limited. Wait a moment before trying again.", 429)
    raise CopilotError("Groq is temporarily unavailable. Your trading services are unaffected.")


def join_wav(parts: list[bytes]) -> bytes:
    output = io.BytesIO()
    signature = None
    with wave.open(output, "wb") as target:
        for part in parts:
            with wave.open(io.BytesIO(part), "rb") as source:
                fmt = (source.getnchannels(), source.getsampwidth(), source.getframerate())
                if signature is None:
                    signature = fmt
                    target.setnchannels(fmt[0])
                    target.setsampwidth(fmt[1])
                    target.setframerate(fmt[2])
                if fmt != signature or source.getcomptype() != "NONE":
                    raise CopilotError("The voice service returned incompatible audio.")
                frames = source.readframes(source.getnframes())
                if not frames:
                    raise CopilotError("The voice service returned empty audio.")
                target.writeframes(frames)
    return output.getvalue()


class GroqCopilotProvider:
    def __init__(self, settings: CopilotSettings, client: httpx.AsyncClient):
        self.settings, self.client = settings, client

    async def request(self, path: str, **kwargs) -> httpx.Response:
        if not self.settings.configured:
            raise CopilotError("Add GROQ_API_KEY to the project's backend environment to enable chat and voice.")
        try:
            response = await self.client.post(BASE + path,
                headers={"Authorization": "Bearer " + self.settings.api_key}, **kwargs)
            check_response(response)
            return response
        except httpx.TimeoutException:
            raise CopilotError("Groq took too long to respond. Please try again.", 504) from None
        except httpx.RequestError:
            raise CopilotError("Could not reach Groq. Check the backend's network connection.") from None

    async def chat(self, messages: list[dict], tools: list[dict], *, allow_tools=True, require_tool=False) -> dict:
        payload = {"model": self.settings.chat_model, "messages": messages,
                   "temperature": .2, "max_completion_tokens": 700}
        if self.settings.chat_model.startswith("openai/gpt-oss-"):
            # Reasoning consumes completion tokens too. Reserve room for the
            # actual answer, and never return internal reasoning to the UI.
            payload.update(reasoning_effort="low", include_reasoning=False,
                           max_completion_tokens=1800)
        if tools:
            payload.update(tools=tools, tool_choice=("required" if require_tool else "auto") if allow_tools else "none",
                           parallel_tool_calls=False)
        response = await self.request("/chat/completions", json=payload)
        try:
            message = response.json()["choices"][0]["message"]
            if not isinstance(message, dict):
                raise ValueError()
            return message
        except (ValueError, KeyError, IndexError, TypeError):
            raise CopilotError("Groq returned an unreadable chat response.", 502) from None

    async def transcribe(self, data: bytes, filename: str, content_type: str) -> str:
        response = await self.request("/audio/transcriptions",
            files={"file": (filename, data, content_type)},
            data={"model": self.settings.stt_model, "language": "en",
                  "response_format": "verbose_json", "temperature": "0",
                  "prompt": "Tradox Indian equities NSE RELIANCE TCS HDFCBANK NIFTY ATR FII DII paper trading."})
        try:
            result = response.json()
            segments = result.get("segments") or []
            if segments and all(float(s.get("no_speech_prob", 0)) > .7 for s in segments):
                return ""
            return str(result.get("text") or "").strip()[:3000]
        except (ValueError, TypeError, AttributeError):
            raise CopilotError("The voice transcript could not be read.", 502) from None

    async def speak(self, text: str) -> bytes:
        chunks = speech_chunks(text)
        if not chunks:
            raise CopilotError("There is no readable text to speak.", 422)
        slots = asyncio.Semaphore(2)

        async def part(chunk):
            async with slots:
                response = await self.request("/audio/speech", json={
                    "model": self.settings.tts_model, "voice": self.settings.voice,
                    "input": chunk, "response_format": "wav"})
                if len(response.content) > 8_000_000:
                    raise CopilotError("The voice response was too large.", 502)
                return response.content
        # gather preserves sentence order even when two requests complete out of order.
        try:
            return join_wav(await asyncio.gather(*(part(chunk) for chunk in chunks)))
        except (wave.Error, EOFError):
            raise CopilotError("Groq returned invalid voice audio.", 502) from None
