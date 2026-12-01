import json
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

import requests

from app.core.config import load_yaml_config
from app.core.logger import setup_logger

logger = setup_logger(__name__)


class NSEEventsClient:
    def __init__(self):
        cfg = load_yaml_config("events_config.yaml")
        self.cfg = cfg["events"]
        self.src = cfg["sources"]
        self.cache_dir = Path(self.cfg["cache_dir"])
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._session: Optional[requests.Session] = None

    def _new_session(self) -> requests.Session:
        s = requests.Session()
        s.headers.update(
            {
                "User-Agent": self.src["user_agent"],
                "Accept": "application/json, text/plain, */*",
                "Accept-Language": "en-US,en;q=0.9",
                "Referer": "https://www.nseindia.com/",
                "Connection": "keep-alive",
            }
        )
        try:
            s.get("https://www.nseindia.com", timeout=self.cfg["request_timeout"])
            time.sleep(0.5)
            s.get(self.src["cookie_bootstrap"], timeout=self.cfg["request_timeout"])
        except Exception as e:
            logger.warning(f"NSE events cookie bootstrap failed: {e}")
        return s

    def _get(self, url: str, params: dict) -> Optional[list | dict]:
        if self._session is None:
            self._session = self._new_session()
        for i in range(self.cfg["retry_count"]):
            try:
                r = self._session.get(
                    url, params=params, timeout=self.cfg["request_timeout"]
                )
                if r.status_code == 200 and r.text.strip().startswith(("{", "[")):
                    return r.json()
                logger.warning(
                    f"NSE events {params} status={r.status_code} try={i + 1}"
                )
            except Exception as e:
                logger.warning(f"NSE events err: {e} try={i + 1}")
            self._session = self._new_session()
            time.sleep(2)
        return None

    def fetch_events(
        self,
        index: str = "equities",
        from_date: str | None = None,
        to_date: str | None = None,
    ) -> Optional[list]:
        """
        Returns list of event dicts with fields typically:
        symbol, company, purpose, bmDate (board meeting), etc.
        """
        params: dict[str, str] = {"index": index}
        if from_date:
            params["from_date"] = from_date
        if to_date:
            params["to_date"] = to_date
        data = self._get(self.src["nse_events_url"], params)
        if data is None:
            return None
        rows = data if isinstance(data, list) else data.get("data", []) or []
        ts = datetime.now().strftime("%Y%m%d_%H%M")
        (self.cache_dir / f"events_{ts}.json").write_text(json.dumps(rows))
        logger.info(f"NSE events fetched: {len(rows)}")
        return rows

    def fetch_corporate_actions(self, index: str = "equities") -> Optional[list]:
        params = {"index": index}
        data = self._get(self.src["nse_corp_actions_url"], params)
        if data is None:
            return None
        rows = data if isinstance(data, list) else data.get("data", []) or []
        ts = datetime.now().strftime("%Y%m%d_%H%M")
        (self.cache_dir / f"corpactions_{ts}.json").write_text(json.dumps(rows))
        logger.info(f"NSE corp actions: {len(rows)}")
        return rows


nse_events = NSEEventsClient()
