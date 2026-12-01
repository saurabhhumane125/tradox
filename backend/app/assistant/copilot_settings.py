"""Dedicated assistant configuration. Broker and other AI keys stay unchanged."""
import os
import re
from dataclasses import dataclass, field
from pathlib import Path

from dotenv import dotenv_values

WORKSPACE = Path(__file__).resolve().parents[3]
MALE_VOICES = frozenset({"austin", "daniel", "troy"})


@dataclass(frozen=True)
class CopilotSettings:
    api_key: str = field(default="", repr=False)
    chat_model: str = "openai/gpt-oss-120b"
    stt_model: str = "whisper-large-v3-turbo"
    tts_model: str = "canopylabs/orpheus-v1-english"
    voice: str = "austin"
    provider: str = "groq"
    live_model: str = "gemini-3.8-live"

    @property
    def configured(self) -> bool:
        return bool(self.api_key.strip())


def load_settings() -> CopilotSettings:
    # Read only assistant-specific fields; never inject these values into os.environ.
    local = dotenv_values(WORKSPACE / ".env") if (WORKSPACE / ".env").exists() else {}

    def value(name: str, default: str = "") -> str:
        # Legacy notifier startup loads D:/tradox/.env into os.environ. An
        # explicit value in THIS project's .env must not be shadowed by that.
        return str(local.get(name) or os.environ.get(name) or default).strip()

    gemini_key = value("COPILOT_GEMINI_API_KEY")
    provider = value("COPILOT_PROVIDER", "gemini" if gemini_key else "groq").lower()
    if provider == "gemini":
        model = value("COPILOT_GEMINI_MODEL", "gemini-3-flash-preview")
        tts = value("COPILOT_GEMINI_TTS_MODEL", "gemini-3.8-flash-lite-tts")
        live = value("COPILOT_GEMINI_LIVE_MODEL", "gemini-3.8-live")
        for identifier in (model, tts, live):
            if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}", identifier):
                raise ValueError("Invalid copilot model identifier")
        return CopilotSettings(api_key=gemini_key, provider="gemini", chat_model=model,
            stt_model=model, tts_model=tts, voice="Charon", live_model=live)

    key = value("GROQ_API_KEY") or value("GROQ_API_KEYS").split(",")[0].strip()
    if not key:
        from app.core.config import get_settings
        keys = get_settings().get_groq_api_keys()
        key = keys[0] if keys else ""
    model = value("GROQ_CHAT_MODEL", CopilotSettings.chat_model)
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9/_.:-]{0,119}", model):
        model = CopilotSettings.chat_model
    voice = value("GROQ_TTS_VOICE", "austin").lower()
    return CopilotSettings(api_key=key, chat_model=model,
        voice=voice if voice in MALE_VOICES else "austin")
