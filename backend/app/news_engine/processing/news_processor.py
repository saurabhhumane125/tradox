from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from app.core.config import load_yaml_config
from app.core.inference_executor import sentiment_inference
from app.core.logger import setup_logger
from app.news_engine.models import ProcessedNews, RawNews
from app.news_engine.news_db import news_db
from app.news_engine.processing.entity_extractor import entity_extractor
from app.news_engine.processing.verifier import news_verifier

logger = setup_logger(__name__)


class NewsProcessor:
    def __init__(self):
        cfg = load_yaml_config("news_config.yaml")
        sentiment_cfg = cfg.get("sentiment", {})
        signal_cfg = cfg.get("signal", {})

        self.high_impact_threshold = float(
            sentiment_cfg.get("high_impact_threshold", 0.7)
        )
        self.min_trust_score = float(signal_cfg.get("min_trust_score", 0.4))
        self.decay_half_life_hours = float(signal_cfg.get("decay_half_life_hours", 48))

        self._sentiment_model: Any = None
        self._sentiment_model_loaded = False

    def _get_sentiment_model(self) -> Any:
        if self._sentiment_model_loaded:
            return self._sentiment_model

        self._sentiment_model_loaded = True
        try:
            from transformers import pipeline

            self._sentiment_model = pipeline(
                "sentiment-analysis",
                model="ProsusAI/finbert",
                device=-1,
            )
            logger.info("FinBERT sentiment model loaded")
        except Exception as exc:
            self._sentiment_model = None
            logger.error(f"FinBERT initialization error: {exc}")

        return self._sentiment_model

    @staticmethod
    def _time_decay(published_at: str, half_life_hours: float) -> float:
        try:
            dt = datetime.fromisoformat(published_at.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            now = datetime.now(timezone.utc)
            age_hours = max(0.0, (now - dt).total_seconds() / 3600.0)
            if half_life_hours <= 0:
                return 1.0
            return 0.5 ** (age_hours / half_life_hours)
        except (ValueError, TypeError):
            return 1.0

    @staticmethod
    def _label(score: float) -> str:
        if score > 0.05:
            return "positive"
        if score < -0.05:
            return "negative"
        return "neutral"

    def _analyze_sentiment(self, text: str) -> tuple[float, str]:
        if not text.strip():
            return 0.0, "neutral"

        model = self._get_sentiment_model()
        if model is None:
            return 0.0, "neutral"

        try:
            raw_result: Any = model(text, truncation=True, max_length=512)
            if not isinstance(raw_result, list) or not raw_result:
                return 0.0, "neutral"

            result = raw_result[0]
            if not isinstance(result, dict):
                return 0.0, "neutral"

            label = str(result.get("label", "")).lower()
            confidence = max(0.0, min(1.0, float(result.get("score", 0.0))))

            if label == "positive":
                return confidence, "positive"
            if label == "negative":
                return -confidence, "negative"
            return 0.0, "neutral"
        except Exception as exc:
            logger.error(f"FinBERT sentiment error: {exc}")
            return 0.0, "neutral"

    async def process(self, news: RawNews) -> ProcessedNews | None:
        if not news.title.strip():
            return None

        if news.trust_score < self.min_trust_score:
            logger.debug(f"Skipping low-trust news: {news.title}")
            return None

        text = f"{news.title} {news.content}".strip()

        # Extract symbols. Default to "MARKET" if general/macro news so it isn't discarded.
        symbols = entity_extractor.extract(text)
        if not symbols:
            symbols = ["MARKET"]

        sentiment_text = f"{news.title}. {news.content[:200]}".strip()
        base_score, sentiment_label = await sentiment_inference.run(
            self._analyze_sentiment, sentiment_text
        )

        verified = False
        verification_status = "unverified"
        verification_source = "local"
        verification_confidence = 0.0
        impact_level = "low"
        event_type = "unknown"

        if abs(base_score) >= self.high_impact_threshold:
            try:
                verification = await news_verifier.verify(news)
                verified = bool(verification.get("verified", False))
                verification_status = str(
                    verification.get("verification_status", "unverified")
                ).lower()
                verification_source = str(
                    verification.get("verification_source", "local")
                )
                verification_confidence = max(
                    0.0, min(1.0, float(verification.get("confidence", 0.0)))
                )
                verifier_sentiment = str(
                    verification.get("sentiment", "neutral")
                ).lower()

                if verifier_sentiment in {"positive", "negative", "neutral"}:
                    sentiment_label = verifier_sentiment

                impact_level = str(verification.get("impact", "low")).lower()
                event_type = str(verification.get("event_type", "unknown")).lower()
            except Exception as exc:
                logger.error(f"News verification error: {exc}")

        decay = self._time_decay(news.published_at, self.decay_half_life_hours)
        final_score = base_score * decay * float(news.trust_score)

        if verification_status == "unverified" or not verified:
            sentiment_label = self._label(final_score)

        now_iso = datetime.now(timezone.utc).isoformat()

        processed = ProcessedNews(
            raw_id=news.raw_id,
            source=news.source,
            title=news.title,
            content=news.content,
            url=news.url,
            published_at=news.published_at,
            trust_score=news.trust_score,
            affected_symbols=symbols,
            sentiment_score=final_score,
            sentiment_label=sentiment_label,
            impact_level=impact_level,
            event_type=event_type,
            verified=verified,
            verification_status=verification_status,
            verification_source=verification_source,
            verification_confidence=verification_confidence,
            processed_at=now_iso,
            source_type=getattr(news, "source_type", ""),
            source_name=getattr(news, "source_name", ""),
            source_id=getattr(news, "source_id", ""),
        )

        await sentiment_inference.run(self._persist_processed, processed, symbols, final_score)

        return processed

    def _persist_processed(self, processed: ProcessedNews, symbols: list[str], score: float) -> None:
        # Reuse the singleton; its methods own short-lived SQLite connections.
        news_db.save_processed(processed)
        self._update_symbol_sentiment(symbols, score)

    def _update_symbol_sentiment(self, symbols: list[str], score: float) -> None:
        for symbol in symbols:
            try:
                current = news_db.get_symbol_sentiment(symbol)
                count = int(current.get("count", 0)) + 1
                news_db.update_symbol_sentiment(symbol, score, count)
            except Exception as exc:
                logger.warning(f"Could not update sentiment for {symbol}: {exc}")

    async def process_batch(self, items: list[RawNews]) -> list[ProcessedNews]:
        results: list[ProcessedNews] = []
        for news in items:
            try:
                processed = await self.process(news)
                if processed is not None:
                    results.append(processed)
            except Exception as exc:
                logger.error(f"News processing error: {exc}")
        return results


news_processor = NewsProcessor()
