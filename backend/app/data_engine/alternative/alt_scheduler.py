# backend/app/data_engine/alternative/alt_scheduler.py
"""
Alternative Data refresh scheduler.
Insider trades: every 30 min during market hours + post-market
Global macro: every 60 min
"""

import asyncio
from datetime import datetime

import pytz
from app.core.logger import setup_logger
from app.data_engine.alternative.global_macro import global_macro
from app.data_engine.alternative.insider_trades import insider_scraper

logger = setup_logger(__name__)
IST = pytz.timezone("Asia/Kolkata")


class AlternativeDataScheduler:
    def __init__(self):
        self._running = False
        self._task = None

    async def start(self):
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._loop())
        logger.info("Alternative Data Scheduler started")

    async def _loop(self):
        # Initial refresh on start
        try:
            await insider_scraper.refresh(days=7)
            await global_macro.refresh_all(days=30)
        except Exception as e:
            logger.error(f"Alt initial refresh: {e}")

        last_macro_run = datetime.now(IST)
        while self._running:
            try:
                await asyncio.sleep(1800)  # 30 min
                await insider_scraper.refresh(days=3)

                now = datetime.now(IST)
                if (now - last_macro_run).total_seconds() >= 3600:
                    await global_macro.refresh_all(days=15)
                    last_macro_run = now
            except Exception as e:
                logger.error(f"Alt scheduler loop: {e}")
                await asyncio.sleep(300)

    async def stop(self):
        self._running = False
        if self._task:
            self._task.cancel()


alt_scheduler = AlternativeDataScheduler()
