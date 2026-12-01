from __future__ import annotations

import json
from typing import Any

from app.core.config import load_yaml_config
from app.core.logger import setup_logger
from app.news_engine.llm.api_rotator import llm_rotator

logger = setup_logger(__name__)


VERIFY_PROMPT = """Analyze this financial news for Indian stock markets.

Title: {title}
Content: {content}

Classify the event and assess whether the claim can be considered corroborated
from the evidence provided.

Respond ONLY with valid JSON:
{{
  "verified": true/false,
  "verification_status": "authoritative/corroborated/unverified",
  "sentiment": "positive/negative/neutral",
  "impact": "high/medium/low",
  "event_type": "results/earnings/order/merger/acquisition/regulatory/management/dividend/fundraising/other/unknown",
  "confidence": 0.0,
  "reason": "brief reason"
}}

Do not mark a claim as verified merely because the source is reputable.
"""


class NewsVerifier:
    def __init__(self):
        cfg = load_yaml_config("news_config.yaml")
        self.high_impact_threshold = float(
            cfg.get("sentiment", {}).get(
                "high_impact_threshold",
                0.7,
            )
        )

    async def verify(self, news: Any) -> dict[str, Any]:
        source = str(getattr(news, "source", "")).upper()

        # Official/authoritative sources are treated as authoritative
        # for the existence of their own published announcement.
        if source in {
            "NSE",
            "NSE_OFFICIAL",
            "BSE",
            "BSE_OFFICIAL",
            "SEBI",
            "RBI",
            "COMPANY_FILING",
        }:
            return {
                "verified": True,
                "verification_status": "authoritative",
                "verification_source": source.lower(),
                "sentiment": "neutral",
                "impact": "high",
                "event_type": "other",
                "confidence": 1.0,
                "reason": "Published by an authoritative market source.",
            }

        prompt = VERIFY_PROMPT.format(
            title=str(getattr(news, "title", "")),
            content=str(getattr(news, "content", ""))[:4000],
        )

        try:
            response = await llm_rotator.complete(prompt)

            if not response:
                raise ValueError("No LLM verification response")

            result = self._parse_response(response)

            if not result:
                raise ValueError("Invalid verifier JSON response")

            verified = bool(result.get("verified", False))

            status = str(
                result.get(
                    "verification_status",
                    "corroborated" if verified else "unverified",
                )
            ).lower()

            if status not in {
                "authoritative",
                "corroborated",
                "unverified",
            }:
                status = "corroborated" if verified else "unverified"

            confidence = max(
                0.0,
                min(
                    1.0,
                    float(
                        result.get(
                            "confidence",
                            0.0,
                        )
                    ),
                ),
            )

            return {
                "verified": verified,
                "verification_status": status,
                "verification_source": "llm_assessment",
                "sentiment": self._valid_value(
                    result.get("sentiment"),
                    {
                        "positive",
                        "negative",
                        "neutral",
                    },
                    "neutral",
                ),
                "impact": self._valid_value(
                    result.get("impact"),
                    {
                        "high",
                        "medium",
                        "low",
                    },
                    "low",
                ),
                "event_type": str(
                    result.get(
                        "event_type",
                        "unknown",
                    )
                ).lower(),
                "confidence": confidence,
                "reason": str(result.get("reason", ""))[:500],
            }

        except Exception as e:
            logger.error(f"News verification error: {e}")

            # LLM failure is NOT factual verification.
            return {
                "verified": False,
                "verification_status": "unverified",
                "verification_source": "local_fallback",
                "sentiment": "neutral",
                "impact": "low",
                "event_type": "unknown",
                "confidence": 0.0,
                "reason": "Verification unavailable.",
            }

    @staticmethod
    def _parse_response(
        response: str,
    ) -> dict[str, Any] | None:
        text = response.strip()

        if text.startswith("```"):
            text = text.strip("`")
            if text.startswith("json"):
                text = text[4:].strip()

        try:
            result = json.loads(text)
            return result if isinstance(result, dict) else None
        except json.JSONDecodeError:
            return None

    @staticmethod
    def _valid_value(
        value: Any,
        allowed: set[str],
        default: str,
    ) -> str:
        value = str(value or "").lower()
        return value if value in allowed else default


news_verifier = NewsVerifier()
