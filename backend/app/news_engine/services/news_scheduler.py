from __future__ import annotations

import asyncio

from app.core.config import load_yaml_config
from app.core.logger import setup_logger
from app.news_engine.processing.news_processor import news_processor
from app.news_engine.sources.bse_scraper import BSEScraper
from app.news_engine.sources.nse_scraper import NSEScraper
from app.news_engine.sources.rss_collector import RSSCollector

logger = setup_logger(__name__)

_telegram_task: asyncio.Task | None = None


class NewsScheduler:
    def __init__(self):
        cfg = load_yaml_config("news_config.yaml")
        sources = cfg.get("sources", {})

        self.rss = RSSCollector()
        self.nse = NSEScraper()
        self.bse = BSEScraper()

        self.rss_interval = int(
            sources.get("rss", {}).get(
                "poll_interval_seconds",
                60,
            )
        )

        self.nse_interval = int(
            sources.get("nse", {}).get(
                "poll_interval_seconds",
                120,
            )
        )

        self.bse_interval = int(
            sources.get("bse", {}).get(
                "poll_interval_seconds",
                120,
            )
        )

        self._running = False
        self._tasks: list[asyncio.Task] = []
        self._started = False

    async def _run_rss(self):
        while self._running:
            try:
                items = await self.rss.collect_all()

                if items:
                    processed = await news_processor.process_batch(items)
                    logger.info(
                        f"RSS collected={len(items)} processed={len(processed)}"
                    )

            except asyncio.CancelledError:
                raise

            except Exception as e:
                logger.error(f"RSS scheduler error: {e}")

            await asyncio.sleep(self.rss_interval)

    async def _run_nse(self):
        while self._running:
            try:
                items = await self.nse.fetch()

                if items:
                    processed = await news_processor.process_batch(items)
                    logger.info(
                        f"NSE collected={len(items)} processed={len(processed)}"
                    )

            except asyncio.CancelledError:
                raise

            except Exception as e:
                logger.error(f"NSE scheduler error: {e}")

            await asyncio.sleep(self.nse_interval)

    async def _run_bse(self):
        while self._running:
            try:
                items = await self.bse.fetch()

                if items:
                    processed = await news_processor.process_batch(items)
                    logger.info(
                        f"BSE collected={len(items)} processed={len(processed)}"
                    )

            except asyncio.CancelledError:
                raise

            except Exception as e:
                logger.error(f"BSE scheduler error: {e}")

            await asyncio.sleep(self.bse_interval)

    async def start(self):
        global _telegram_task

        if self._started:
            logger.info("News scheduler already running")
            return

        self._started = True
        self._running = True

        self._tasks = [
            asyncio.create_task(
                self._run_rss(),
                name="news-rss",
            ),
            asyncio.create_task(
                self._run_nse(),
                name="news-nse",
            ),
            asyncio.create_task(
                self._run_bse(),
                name="news-bse",
            ),
        ]

        cfg = load_yaml_config("news_config.yaml")
        telegram_enabled = bool(
            cfg.get("sources", {}).get("telegram", {}).get("enabled", False)
        )

        if telegram_enabled:
            if _telegram_task is None or _telegram_task.done():
                from app.news_engine.sources.telegram_listener import (
                    TelegramListener,
                )

                telegram_listener = TelegramListener()

                _telegram_task = asyncio.create_task(
                    telegram_listener.start(),
                    name="news-telegram",
                )

                logger.info("Telegram listener started")
            else:
                logger.info("Telegram listener already running")

        logger.info("News scheduler started")

    async def stop(self):
        global _telegram_task

        if not self._started:
            return

        self._running = False

        for task in self._tasks:
            task.cancel()

        if self._tasks:
            await asyncio.gather(
                *self._tasks,
                return_exceptions=True,
            )

        self._tasks.clear()

        if _telegram_task is not None:
            _telegram_task.cancel()

            await asyncio.gather(
                _telegram_task,
                return_exceptions=True,
            )

            _telegram_task = None

        self._started = False

        logger.info("News scheduler stopped")


news_scheduler = NewsScheduler()
