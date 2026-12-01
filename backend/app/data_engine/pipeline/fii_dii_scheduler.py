import asyncio
from datetime import datetime

import pytz

from app.core.logger import setup_logger
from app.core.inference_executor import market_data_work
from app.data_engine.sources.nse_fii_dii import nse_fii_dii
from app.data_engine.storage.fii_dii_store import fii_dii_store

logger = setup_logger(__name__)
IST = pytz.timezone("Asia/Kolkata")


class FiiDiiScheduler:
    def __init__(self):
        self._task = None
        self._running = False

    async def fetch_and_store(self) -> dict | None:
        return await market_data_work.run(self._fetch_and_store_sync)

    def _fetch_and_store_sync(self) -> dict | None:
        cash = nse_fii_dii.fetch_cash_today()
        fno = nse_fii_dii.fetch_fno_today()
        if cash is None and fno is None:
            logger.warning("FII/DII: no data fetched")
            return None
        return fii_dii_store.upsert_today(cash, fno)

    async def _loop(self):
        """
        Fetches at 18:30 IST (primary) and 21:00 IST (final).
        Also runs once on startup if today's row missing.
        """
        # bootstrap
        latest = fii_dii_store.get_latest()
        today_str = datetime.now(IST).date().isoformat()
        if not latest or latest["date"] != today_str:
            try:
                await self.fetch_and_store()
            except Exception as e:
                logger.warning(f"FII/DII bootstrap failed: {e}")

        while self._running:
            now = datetime.now(IST)
            hm = now.strftime("%H:%M")
            if hm in ("18:30", "21:00"):
                try:
                    await self.fetch_and_store()
                except Exception as e:
                    logger.error(f"FII/DII scheduled fetch failed: {e}")
                await asyncio.sleep(70)
            else:
                await asyncio.sleep(30)

    def start(self):
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._loop())
        logger.info("FII/DII scheduler started")

    def stop(self):
        self._running = False


fii_dii_scheduler = FiiDiiScheduler()
