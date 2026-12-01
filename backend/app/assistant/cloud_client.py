import os
import time
from itertools import cycle

import httpx

from app.core.config import load_yaml_config
from app.core.logger import setup_logger

logger = setup_logger(__name__)


class GroqClient:
    """Multi-key rotator. Auto-fallback on 401/429/5xx."""

    def __init__(self):
        cfg = load_yaml_config("assistant_config.yaml")["cloud_router"]
        self.enabled = bool(cfg["enabled"])
        self.model = cfg["model"]
        self.base = "https://api.groq.com/openai/v1"

        keys_str = (
            os.getenv("GROQ_API_KEYS", "") or os.getenv("GROQ_API_KEY", "")
        ).strip()
        self.keys = [
            k.strip() for k in keys_str.split(",") if k.strip().startswith("gsk_")
        ]
        self._cycle = cycle(self.keys) if self.keys else None
        self._bad_keys: dict[str, float] = {}  # key → cooldown_until_ts
        self.cooldown_seconds = 60

    def available(self) -> bool:
        return self.enabled and bool(self.keys)

    def _next_key(self) -> str | None:
        if not self._cycle:
            return None
        now = time.time()
        for _ in range(len(self.keys)):
            k = next(self._cycle)
            if self._bad_keys.get(k, 0) < now:
                return k
        return None  # all keys in cooldown

    def _mark_bad(self, key: str, seconds: int | None = None):

        self._bad_keys[key] = time.time() + (seconds or self.cooldown_seconds)

    def chat(self, messages: list[dict], tools: list[dict] | None = None) -> dict:

        if not self.available():
            return {"error": "groq not configured"}

        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": 0.3,
            "max_tokens": 1024,
        }
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"

        last_err = "no keys available"
        for attempt in range(min(len(self.keys), 5)):
            key = self._next_key()
            if not key:
                break
            headers = {
                "Authorization": f"Bearer {key}",
                "Content-Type": "application/json",
            }
            try:
                with httpx.Client(timeout=60) as c:
                    r = c.post(
                        f"{self.base}/chat/completions", headers=headers, json=payload
                    )
                if r.status_code == 200:
                    data = r.json()
                    choice = (data.get("choices") or [{}])[0]
                    msg = choice.get("message", {})
                    return {
                        "message": {
                            "content": msg.get("content", ""),
                            "tool_calls": msg.get("tool_calls", []),
                        },
                        "key_index": self.keys.index(key),
                    }
                if r.status_code in (401, 403):
                    self._mark_bad(key, seconds=3600)  # invalid key: cool 1h
                    last_err = f"401/403 on key #{self.keys.index(key)}"
                    continue
                if r.status_code == 429:
                    self._mark_bad(key, seconds=90)  # rate-limited: cool 90s
                    last_err = f"429 rate limit on key #{self.keys.index(key)}"
                    continue
                if r.status_code >= 500:
                    self._mark_bad(key, seconds=30)
                    last_err = f"{r.status_code} server err"
                    continue
                last_err = r.text[:200]
                break
            except Exception as e:
                self._mark_bad(key, seconds=30)
                last_err = str(e)
                continue

        logger.warning(f"groq all keys failed: {last_err}")
        return {"error": last_err}

    def status(self) -> dict:
        now = time.time()
        return {
            "total_keys": len(self.keys),
            "bad_keys": sum(1 for t in self._bad_keys.values() if t > now),
            "model": self.model,
            "enabled": self.enabled,
        }


groq_client = GroqClient()
