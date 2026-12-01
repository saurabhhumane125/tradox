import asyncio
from datetime import datetime

import pytz

from app.core.config import load_yaml_config
from app.core.logger import setup_logger
from app.core.inference_executor import market_data_work
from app.feature_engine.features.options_flow import options_flow

logger = setup_logger(__name__)
IST = pytz.timezone("Asia/Kolkata")


class OptionsScheduler:
    def __init__(self):
        cfg = load_yaml_config("options_config.yaml")["options"]
        self.stock_interval = int(cfg["refresh_interval_seconds"])
        self.index_interval = int(cfg["live_index_refresh_seconds"])
        self.skip_first = int(cfg["skip_first_minutes"])
        self.skip_last = int(cfg["skip_last_minutes"])
        self.stocks = list(cfg.get("min_fno_stocks", []))
        self._stock_task = None
        self._index_task = None
        self._running = False

    def _in_market_window(self) -> bool:
        now = datetime.now(IST)
        if now.weekday() >= 5:
            return False
        hm = now.hour * 60 + now.minute
        open_min = 9 * 60 + 15 + self.skip_first
        close_min = 15 * 60 + 30 - self.skip_last
        return open_min <= hm <= close_min

    async def _stock_loop(self):
        while self._running:
            if self._in_market_window():
                for sym in self.stocks:
                    try:
                        await market_data_work.run(options_flow.fetch_and_store, sym, kind="stock")
                    except Exception as e:
                        logger.error(f"opt stock {sym} error: {e}")
                    await asyncio.sleep(1.2)  # be polite to NSE
            await asyncio.sleep(self.stock_interval)

    async def _index_loop(self):
        while self._running:
            if self._in_market_window():
                try:
                    await market_data_work.run(options_flow.fetch_and_store, "NIFTY", kind="index")
                    await market_data_work.run(options_flow.fetch_and_store, "BANKNIFTY", kind="index")
                except Exception as e:
                    logger.error(f"opt index error: {e}")
            await asyncio.sleep(self.index_interval)

    def start(self):
        if self._running:
            return
        self._running = True
        self._stock_task = asyncio.create_task(self._stock_loop())
        self._index_task = asyncio.create_task(self._index_loop())
        logger.info("Options scheduler started")

    def stop(self):
        self._running = False


options_scheduler = OptionsScheduler()
