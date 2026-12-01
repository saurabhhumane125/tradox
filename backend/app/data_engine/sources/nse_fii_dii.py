import json
import time
from datetime import datetime
from pathlib import Path

import requests

from app.core.config import load_yaml_config
from app.core.logger import setup_logger

logger = setup_logger(__name__)


class NSEFiiDiiClient:
    """
    Scrapes NSE FII/DII cash + derivatives daily flows.
    Uses cookie-bootstrap (NSE requires session cookies).
    Caches to disk. Idempotent per-day.
    """

    def __init__(self):
        cfg = load_yaml_config("fii_dii_config.yaml")
        self.cfg = cfg["fii_dii"]
        self.src = cfg["sources"]
        self.cache_dir = Path(self.cfg["cache_dir"])
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._session: requests.Session | None = None

    def _new_session(self) -> requests.Session:
        s = requests.Session()
        s.headers.update(
            {
                "User-Agent": self.src["user_agent"],
                "Accept": "application/json, text/plain, */*",
                "Accept-Language": "en-US,en;q=0.9",
                "Referer": "https://www.nseindia.com/reports/fii-dii",
                "Connection": "keep-alive",
            }
        )
        try:
            # bootstrap cookies
            s.get(self.src["cookie_bootstrap"], timeout=self.cfg["request_timeout"])
        except Exception as e:
            logger.warning(f"NSE cookie bootstrap failed: {e}")
        return s

    def _get(self, url: str) -> dict | None:
        if self._session is None:
            self._session = self._new_session()
        for attempt in range(self.cfg["retry_count"]):
            try:
                r = self._session.get(url, timeout=self.cfg["request_timeout"])
                if r.status_code == 200 and r.text.strip().startswith(("{", "[")):
                    return r.json()
                logger.warning(
                    f"NSE {url} status={r.status_code} attempt={attempt + 1}"
                )
            except Exception as e:
                logger.warning(f"NSE fetch error: {e} attempt={attempt + 1}")
            # refresh session on failure
            self._session = self._new_session()
            time.sleep(self.cfg["retry_delay_sec"])
        return None

    def _cache_path(self, kind: str, date_str: str) -> Path:
        return self.cache_dir / f"{kind}_{date_str}.json"

    def fetch_cash_today(self) -> list[dict] | None:
        date_str = datetime.now().strftime("%Y%m%d")
        cache = self._cache_path("cash", date_str)
        if cache.exists():
            try:
                return json.loads(cache.read_text())
            except Exception:
                pass
        data = self._get(self.src["primary_cash"])
        if data is None:
            return None
        rows = data if isinstance(data, list) else data.get("data", [])
        cache.write_text(json.dumps(rows))
        logger.info(f"FII/DII cash fetched: {len(rows)} rows")
        return rows

    def fetch_fno_today(self) -> list[dict] | None:
        date_str = datetime.now().strftime("%Y%m%d")
        cache = self._cache_path("fno", date_str)
        if cache.exists():
            try:
                return json.loads(cache.read_text())
            except Exception:
                pass
        data = self._get(self.src["primary_fno"])
        if data is None:
            return None
        rows = data if isinstance(data, list) else data.get("data", [])
        cache.write_text(json.dumps(rows))
        logger.info(f"FII/DII F&O fetched: {len(rows)} rows")
        return rows

    def fetch_historical(self, days: int = 400) -> list[dict] | None:
        """
        NSE archive endpoint for FII/DII history.
        Returns list of {date, fii_net, dii_net, ...}
        Endpoints for reference:
          - NSE: https://www.nseindia.com/api/fiidiiTradeReact
          - MoneyControl: https://www.moneycontrol.com/stocks/marketstats/fii_dii_activity/index.php
        """
        # Production historical seeding is handled via the backfill script
        return None


nse_fii_dii = NSEFiiDiiClient()
