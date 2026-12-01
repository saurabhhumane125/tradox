import json
import time
from datetime import datetime
from pathlib import Path
from typing import Optional

import requests

from app.core.config import load_yaml_config
from app.core.logger import setup_logger

logger = setup_logger(__name__)


class NSEOptionsClient:
    """
    Fetches NSE option chain (index + stocks). Public JSON endpoints.
    Requires cookie bootstrap (same trick as FII/DII).
    Caches to disk per fetch cycle.
    """

    def __init__(self):
        cfg = load_yaml_config("options_config.yaml")
        self.cfg = cfg["options"]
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
                "Referer": "https://www.nseindia.com/option-chain",
                "Connection": "keep-alive",
            }
        )
        try:
            s.get("https://www.nseindia.com", timeout=self.cfg["request_timeout"])
            time.sleep(0.5)
            s.get(self.src["cookie_bootstrap"], timeout=self.cfg["request_timeout"])
        except Exception as e:
            logger.warning(f"NSE options cookie bootstrap failed: {e}")
        return s

    def _get(self, url: str, params: dict) -> Optional[dict]:
        if self._session is None:
            self._session = self._new_session()
        for attempt in range(self.cfg["retry_count"]):
            try:
                r = self._session.get(
                    url, params=params, timeout=self.cfg["request_timeout"]
                )
                if r.status_code == 200 and r.text.strip().startswith(("{", "[")):
                    return r.json()
                logger.warning(
                    f"NSE opt {params} status={r.status_code} attempt={attempt + 1}"
                )
            except Exception as e:
                logger.warning(f"NSE opt fetch error: {e} attempt={attempt + 1}")
            self._session = self._new_session()
            time.sleep(self.cfg["retry_delay_sec"])
        return None

    def _cache_write(self, kind: str, symbol: str, data: dict) -> Path:
        ts = datetime.now().strftime("%Y%m%d_%H%M")
        p = self.cache_dir / f"{kind}_{symbol}_{ts}.json"
        try:
            p.write_text(json.dumps(data))
        except Exception:
            pass
        return p

    def fetch_index(self, symbol: str = "NIFTY") -> Optional[dict]:
        data = self._get(self.src["index_url"], {"symbol": symbol})
        if data:
            self._cache_write("idx", symbol, data)
        return data

    def fetch_stock(self, symbol: str) -> Optional[dict]:
        data = self._get(self.src["stock_url"], {"symbol": symbol})
        if data:
            self._cache_write("stk", symbol, data)
        return data


nse_options = NSEOptionsClient()
