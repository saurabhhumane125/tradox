from __future__ import annotations

import asyncio

import polars as pl

from app.core.config import get_stocks_config, load_yaml_config
from app.core.logger import setup_logger
from app.core.inference_executor import model_inference
from app.feature_engine.feature_store import feature_store
from app.news_engine.news_db import news_db

logger = setup_logger(__name__)


class SentimentInjector:
    def __init__(self):
        stocks = get_stocks_config()["universe"]["stocks"]

        self.symbols = [
            str(stock["symbol"]).strip().upper()
            for stock in stocks
            if str(stock.get("symbol", "")).strip()
        ]

    @staticmethod
    def _get_configured_timeframes() -> list[str]:
        config = load_yaml_config("feature_config.yaml")

        intervals = config.get(
            "intervals",
            {},
        )

        timeframes = intervals.get(
            "enabled",
            [],
        )

        if not isinstance(timeframes, list):
            logger.warning("feature_config.yaml intervals.enabled must be a list")
            return []

        return [
            str(timeframe).strip() for timeframe in timeframes if str(timeframe).strip()
        ]

    def inject_all(
        self,
        timeframes: list[str] | None = None,
    ) -> int:
        selected_timeframes: list[str]

        if timeframes is None:
            selected_timeframes = self._get_configured_timeframes()
        else:
            selected_timeframes = [
                str(timeframe).strip()
                for timeframe in timeframes
                if str(timeframe).strip()
            ]

        if not selected_timeframes:
            logger.warning("No timeframes available for sentiment injection")
            return 0

        injected = 0

        for symbol in self.symbols:
            try:
                sentiment = news_db.get_symbol_sentiment(symbol)

                score = float(
                    sentiment.get(
                        "score",
                        0.0,
                    )
                )

                count = int(
                    sentiment.get(
                        "count",
                        0,
                    )
                )

                updated_at = str(
                    sentiment.get(
                        "updated_at",
                        "",
                    )
                    or ""
                )

            except Exception as exc:
                logger.warning(f"Could not read sentiment for {symbol}: {exc}")
                continue

            for timeframe in selected_timeframes:
                try:
                    df = feature_store.get_latest(
                        symbol,
                        timeframe,
                        rows=200,
                    )

                    if df.is_empty():
                        continue

                    df = df.with_columns(
                        [
                            pl.lit(score).alias("news_sentiment_score"),
                            pl.lit(count).alias("news_article_count"),
                            pl.lit(updated_at).alias("news_updated_at"),
                        ]
                    )

                    feature_store.set_latest(
                        symbol,
                        timeframe,
                        df,
                    )

                    injected += 1

                except Exception as exc:
                    logger.warning(
                        f"Sentiment injection failed for {symbol}/{timeframe}: {exc}"
                    )

        return injected

    async def inject_loop(
        self,
        interval_seconds: int = 300,
    ) -> None:
        if interval_seconds <= 0:
            raise ValueError("interval_seconds must be greater than 0")

        logger.info(f"Sentiment injection loop started (interval={interval_seconds}s)")

        while True:
            try:
                # Serialize feature-cache updates with inference reads.
                injected = await model_inference.run(self.inject_all)

                logger.info(
                    f"Sentiment injected into {injected} symbol/timeframe pairs"
                )

            except asyncio.CancelledError:
                logger.info("Sentiment injection loop stopped")
                raise

            except Exception as exc:
                logger.error(f"Sentiment injection error: {exc}")

            await asyncio.sleep(interval_seconds)


sentiment_injector = SentimentInjector()
