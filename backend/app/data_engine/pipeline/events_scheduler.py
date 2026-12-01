import asyncio
from datetime import date, datetime, timedelta

import pytz

from app.core.config import load_yaml_config
from app.core.logger import setup_logger
from app.core.inference_executor import market_data_work
from app.data_engine.sources.nse_events import nse_events
from app.data_engine.storage.events_store import events_store

logger = setup_logger(__name__)
IST = pytz.timezone("Asia/Kolkata")


class EventsScheduler:
    def __init__(self):
        cfg = load_yaml_config("events_config.yaml")
        self.cfg = cfg["events"]
        self.interval = int(self.cfg["refresh_interval_seconds"])
        self.static = self.cfg["static"]
        self._task = None
        self._running = False

    def _seed_static(self):
        """Insert budget/rbi/fomc dates once."""
        for d in self.static.get("budget_dates", []):
            events_store.upsert(
                {
                    "event_date": d,
                    "event_type": "budget",
                    "title": "Union Budget",
                    "source": "static",
                }
            )
        for d in self.static.get("rbi_policy_dates", []):
            events_store.upsert(
                {
                    "event_date": d,
                    "event_type": "rbi",
                    "title": "RBI Monetary Policy",
                    "source": "static",
                }
            )
        for d in self.static.get("fed_fomc_dates", []):
            events_store.upsert(
                {
                    "event_date": d,
                    "event_type": "fomc",
                    "title": "US Fed FOMC",
                    "source": "static",
                }
            )
        # Add every Thursday for next 60 days as expiry
        today = date.today()
        for i in range(60):
            d = today + timedelta(days=i)
            if d.weekday() == 3:
                events_store.upsert(
                    {
                        "event_date": d.isoformat(),
                        "event_type": "expiry",
                        "title": "Weekly Options Expiry",
                        "source": "static",
                    }
                )

    async def fetch_earnings_and_corp(self) -> dict:
        return await market_data_work.run(self._fetch_earnings_and_corp_sync)

    def _fetch_earnings_and_corp_sync(self) -> dict:
        stats = {"earnings": 0, "corp_actions": 0}
        try:
            events = nse_events.fetch_events(index="equities") or []
            for ev in events:
                purpose = str(ev.get("purpose") or "").lower()
                sym = ev.get("symbol") or ev.get("companyName")
                bm_date = ev.get("bmDate") or ev.get("date")
                if not bm_date or not sym:
                    continue
                try:
                    d = datetime.strptime(bm_date, "%d-%b-%Y").date().isoformat()
                except Exception:
                    try:
                        d = datetime.strptime(bm_date, "%Y-%m-%d").date().isoformat()
                    except Exception:
                        continue
                etype = (
                    "earnings"
                    if any(
                        k in purpose
                        for k in ("result", "earnings", "quarterly", "financial")
                    )
                    else "other"
                )
                events_store.upsert(
                    {
                        "event_date": d,
                        "symbol": str(sym).upper(),
                        "event_type": etype,
                        "title": ev.get("purpose", ""),
                        "purpose": purpose,
                        "source": "nse_events",
                        "meta": ev,
                    }
                )
                if etype == "earnings":
                    stats["earnings"] += 1
        except Exception as e:
            logger.warning(f"earnings fetch error: {e}")

        try:
            actions = nse_events.fetch_corporate_actions(index="equities") or []
            for a in actions:
                sym = a.get("symbol")
                ex_date = a.get("exDate")
                subject = str(a.get("subject") or "").lower()
                if not sym or not ex_date:
                    continue
                try:
                    d = datetime.strptime(ex_date, "%d-%b-%Y").date().isoformat()
                except Exception:
                    d = ex_date
                if "dividend" in subject:
                    etype = "dividend"
                elif "split" in subject:
                    etype = "split"
                elif "bonus" in subject:
                    etype = "bonus"
                else:
                    etype = "other"
                events_store.upsert(
                    {
                        "event_date": d,
                        "symbol": str(sym).upper(),
                        "event_type": etype,
                        "title": a.get("subject", ""),
                        "source": "nse_corp",
                        "meta": a,
                    }
                )
                stats["corp_actions"] += 1
        except Exception as e:
            logger.warning(f"corp actions fetch error: {e}")

        return stats

    async def _loop(self):
        await market_data_work.run(self._seed_static)
        try:
            await self.fetch_earnings_and_corp()
        except Exception as e:
            logger.error(f"events bootstrap error: {e}")
        while self._running:
            await asyncio.sleep(self.interval)
            try:
                res = await self.fetch_earnings_and_corp()
                logger.info(f"events refreshed: {res}")
            except Exception as e:
                logger.error(f"events loop error: {e}")

    def start(self):
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._loop())
        logger.info("Events scheduler started")

    def stop(self):
        self._running = False


events_scheduler = EventsScheduler()
