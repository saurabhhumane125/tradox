from __future__ import annotations

import asyncio
import hashlib
import time
from collections import deque
from typing import Optional

import httpx

from app.core.config import get_settings, load_yaml_config
from app.core.logger import setup_logger

logger = setup_logger(__name__)


class LLMAPIRotator:
    def __init__(self):
        cfg = load_yaml_config("news_config.yaml")
        self.providers = cfg["llm"]["providers"]
        self.enabled = bool(cfg["llm"]["enabled"])
        self.cache_hours = int(cfg["llm"]["cache_hours"])
        self._min_gap_seconds = float(
            cfg["llm"].get("throttle", {}).get("min_gap_seconds", 2.0)
        )
        self._last_call_ts = 0.0
        self._cache: dict[str, dict] = {}
        self._call_times: dict[str, deque] = {}
        self._groq_index = 0
        self._google_index = 0

    def _cache_key(self, prompt: str) -> str:
        return hashlib.sha256(prompt.encode("utf-8")).hexdigest()

    def _cache_get(self, key: str) -> Optional[str]:
        item = self._cache.get(key)

        if not item:
            return None

        if time.time() - item["created_at"] > self.cache_hours * 3600:
            self._cache.pop(key, None)
            return None

        return item["text"]

    def _cache_set(
        self,
        key: str,
        text: str,
    ) -> None:
        self._cache[key] = {
            "text": text,
            "created_at": time.time(),
        }

    def _allowed(
        self,
        key_id: str,
        rpm_limit: int,
    ) -> bool:
        now = time.time()
        calls = self._call_times.setdefault(
            key_id,
            deque(),
        )

        while calls and (now - calls[0]) >= 60:
            calls.popleft()

        return len(calls) < rpm_limit

    def _record(self, key_id: str) -> None:
        self._call_times.setdefault(
            key_id,
            deque(),
        ).append(time.time())

    async def _throttle(self) -> None:
        now = time.time()
        gap = now - self._last_call_ts

        if gap < self._min_gap_seconds:
            await asyncio.sleep(self._min_gap_seconds - gap)

        self._last_call_ts = time.time()

    async def _call_groq(
        self,
        prompt: str,
        model: str,
        rpm_limit: int,
    ) -> Optional[str]:
        keys = get_settings().get_groq_api_keys()

        if not keys:
            return None

        for _ in range(len(keys)):
            index = self._groq_index % len(keys)
            api_key = keys[index]
            key_id = f"groq_{index}"

            self._groq_index = (self._groq_index + 1) % len(keys)

            if not self._allowed(
                key_id,
                rpm_limit,
            ):
                continue

            try:
                await self._throttle()

                async with httpx.AsyncClient(timeout=20.0) as client:
                    response = await client.post(
                        "https://api.groq.com/openai/v1/chat/completions",
                        headers={
                            "Authorization": (f"Bearer {api_key}"),
                            "Content-Type": ("application/json"),
                        },
                        json={
                            "model": model,
                            "messages": [
                                {
                                    "role": "user",
                                    "content": prompt,
                                }
                            ],
                            "temperature": 0.1,
                            "max_tokens": 180,
                        },
                    )

                if response.status_code == 429:
                    logger.warning(f"Groq key {index} rate limited")
                    continue

                response.raise_for_status()

                data = response.json()
                choices = data.get("choices")

                if (
                    not isinstance(choices, list)
                    or not choices
                    or not isinstance(
                        choices[0],
                        dict,
                    )
                ):
                    logger.warning(f"Groq key {index} returned an invalid response")
                    continue

                message = choices[0].get("message")

                if not isinstance(message, dict):
                    continue

                content = message.get("content")

                if (
                    not isinstance(
                        content,
                        str,
                    )
                    or not content.strip()
                ):
                    continue

                self._record(key_id)
                return content.strip()

            except Exception as exc:
                logger.warning(f"Groq key {index} failed: {exc}")

        return None

    async def _call_google(
        self,
        prompt: str,
        model: str,
        rpm_limit: int,
    ) -> Optional[str]:
        settings = get_settings()

        getter_fn = getattr(
            settings,
            "get_google_ai_api_keys",
            None,
        )

        if callable(getter_fn):
            raw_res = getter_fn()

            keys: list[str] = (
                list(raw_res)
                if isinstance(
                    raw_res,
                    (list, tuple),
                )
                else []
            )
        else:
            raw = str(
                getattr(
                    settings,
                    "google_ai_api_keys",
                    "",
                )
                or getattr(
                    settings,
                    "google_ai_api_key",
                    "",
                )
                or ""
            )

            keys = [key.strip() for key in raw.split(",") if key.strip()]

        if not keys:
            return None

        for _ in range(len(keys)):
            index = self._google_index % len(keys)

            api_key = keys[index]
            key_id = f"google_{index}"

            self._google_index = (self._google_index + 1) % len(keys)

            if not self._allowed(
                key_id,
                rpm_limit,
            ):
                continue

            try:
                await self._throttle()

                async with httpx.AsyncClient(timeout=20.0) as client:
                    response = await client.post(
                        (
                            "https://generativelanguage.googleapis.com/"
                            f"v1beta/models/{model}:generateContent"
                        ),
                        params={"key": api_key},
                        json={
                            "contents": [{"parts": [{"text": prompt}]}],
                            "generationConfig": {
                                "maxOutputTokens": 180,
                            },
                        },
                    )

                if response.status_code == 429:
                    logger.warning(f"Google key {index} rate limited")
                    continue

                response.raise_for_status()

                data = response.json()
                candidates = data.get("candidates")

                if (
                    not isinstance(
                        candidates,
                        list,
                    )
                    or not candidates
                ):
                    logger.warning(f"Google key {index} returned no candidates")
                    continue

                candidate = candidates[0]

                if not isinstance(
                    candidate,
                    dict,
                ):
                    continue

                content = candidate.get("content")

                if not isinstance(
                    content,
                    dict,
                ):
                    continue

                parts = content.get("parts")

                if not isinstance(parts, list) or not parts:
                    continue

                text = parts[0].get("text")

                if (
                    not isinstance(
                        text,
                        str,
                    )
                    or not text.strip()
                ):
                    continue

                self._record(key_id)
                return text.strip()

            except Exception as exc:
                logger.warning(f"Google key {index} failed: {exc}")

        return None

    async def complete(
        self,
        prompt: str,
    ) -> Optional[str]:
        if not self.enabled:
            return None

        if not prompt or not prompt.strip():
            return None

        cache_key = self._cache_key(prompt)

        cached = self._cache_get(cache_key)

        if cached:
            return cached

        caller_map = {
            "groq": self._call_groq,
            "google": self._call_google,
        }

        for provider in self.providers:
            name = str(provider["name"]).lower()

            model = str(provider["model"])

            rpm = int(provider["rpm_limit"])

            caller = caller_map.get(name)

            if not caller:
                logger.warning(f"Unsupported LLM provider: {name}")
                continue

            result = await caller(
                prompt,
                model,
                rpm,
            )

            if result:
                self._cache_set(
                    cache_key,
                    result,
                )
                return result

        logger.warning("All LLM providers exhausted; local fallback active")
        return None


llm_rotator = LLMAPIRotator()
