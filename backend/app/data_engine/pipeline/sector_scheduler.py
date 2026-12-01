import asyncio
from datetime import date, datetime

import pytz

from app.core.config import load_yaml_config
from app.core.logger import setup_logger
from app.core.inference_executor import market_data_work
from app.data_engine.sources.nse_sectors import nse_sectors
from app.data_engine.storage.sector_store import sector_store
from app.feature_engine.features.sector_rotation import INDEX_TO_SECTOR

logger = setup_logger(__name__)
IST = pytz.timezone("Asia/Kolkata")


class SectorScheduler:
    def __init__(self):
        cfg = load_yaml_config("events_config.yaml")
        self.cfg = cfg["sector_rotation"]
        self.interval = int(self.cfg["refresh_interval_seconds"])
        self._task = None
        self._running = False

    def _in_market_window(self) -> bool:
        now = datetime.now(IST)
        if now.weekday() >= 5:
            return False
        hm = now.hour * 60 + now.minute
        return (9 * 60 + 15) <= hm <= (15 * 60 + 45)

    async def fetch_once(self) -> int:
        return await market_data_work.run(self._fetch_once_sync)

    def _fetch_once_sync(self) -> int:
        data = nse_sectors.fetch_all_indices()
        if not data:
            return 0
        today = date.today().isoformat()
        n = 0

        # Rank by composite score: 0.5×1d + 0.3×5d(approx from percentChange) + 0.2×20d
        # NSE all-indices only gives current pct; store daily and compute 5d/20d from history.
        rows = []
        for row in data:
            name = str(row.get("indexSymbol") or row.get("index") or "").upper().strip()
            sector = INDEX_TO_SECTOR.get(name)
            if not sector:
                continue
            last = float(row.get("last") or 0)
            pct1 = float(row.get("percentChange") or 0)
            # Compute 5d/20d from stored history
            hist = sector_store.get_history(sector, days=25)
            hist_sorted = sorted(hist, key=lambda x: x["date"])  # oldest first
            pct5 = pct20 = 0.0
            if len(hist_sorted) >= 5:
                p5 = float(hist_sorted[-5]["last_price"] or 0)
                if p5:
                    pct5 = round((last - p5) / p5 * 100, 3)
            if len(hist_sorted) >= 20:
                p20 = float(hist_sorted[-20]["last_price"] or 0)
                if p20:
                    pct20 = round((last - p20) / p20 * 100, 3)

            rank_score = round(pct1 * 0.5 + pct5 * 0.3 + pct20 * 0.2, 3)
            rows.append(
                {
                    "date": today,
                    "sector": sector,
                    "index_name": name,
                    "last_price": last,
                    "pct_change_1d": pct1,
                    "pct_change_5d": pct5,
                    "pct_change_20d": pct20,
                    "rank_score": rank_score,
                }
            )

        # Dedup by sector (some sectors have multiple indices → keep max rank_score)
        by_sector = {}
        for r in rows:
            s = r["sector"]
            if s not in by_sector or r["rank_score"] > by_sector[s]["rank_score"]:
                by_sector[s] = r
        for r in by_sector.values():
            sector_store.upsert(r)
            n += 1
        logger.info(f"sector rotation updated: {n} sectors")
        return n

    async def _loop(self):
        # Bootstrap
        try:
            await self.fetch_once()
        except Exception as e:
            logger.error(f"sector bootstrap err: {e}")
        while self._running:
            await asyncio.sleep(self.interval)
            if self._in_market_window():
                try:
                    await self.fetch_once()
                except Exception as e:
                    logger.error(f"sector loop err: {e}")

    def start(self):
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._loop())
        logger.info("Sector scheduler started")

    def stop(self):
        self._running = False


sector_scheduler = SectorScheduler()
