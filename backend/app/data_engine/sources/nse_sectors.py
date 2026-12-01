import time
from typing import Optional

import requests

from app.core.config import load_yaml_config
from app.core.logger import setup_logger

logger = setup_logger(__name__)


class NSESectorsClient:
    def __init__(self):
        cfg = load_yaml_config("events_config.yaml")
        self.cfg = cfg["events"]
        self.src = cfg["sources"]
        self._session: Optional[requests.Session] = None

    def _new_session(self):
        s = requests.Session()
        s.headers.update(
            {
                "User-Agent": self.src["user_agent"],
                "Accept": "application/json",
                "Referer": "https://www.nseindia.com/",
            }
        )
        try:
            s.get("https://www.nseindia.com", timeout=self.cfg["request_timeout"])
            time.sleep(0.5)
        except Exception as e:
            logger.warning(f"NSE sectors bootstrap failed: {e}")
        return s

    def fetch_all_indices(self) -> Optional[list]:
        if self._session is None:
            self._session = self._new_session()
        for i in range(self.cfg["retry_count"]):
            try:
                r = self._session.get(
                    self.src["nse_all_indices_url"], timeout=self.cfg["request_timeout"]
                )
                if r.status_code == 200 and r.text.strip().startswith(("{", "[")):
                    data = r.json()
                    return data.get("data", []) if isinstance(data, dict) else data
                logger.warning(f"NSE indices status={r.status_code} try={i + 1}")
            except Exception as e:
                logger.warning(f"NSE indices err: {e} try={i + 1}")
            self._session = self._new_session()
            time.sleep(2)
        return None


nse_sectors = NSESectorsClient()
