# backend/app/data_engine/alternative/global_macro.py
"""
Global Macro Context Feed via direct HTTP chart API (100% free, 0 external libs).
Symbols: DX-Y.NYB (DXY), BZ=F (Brent), ^TNX (US 10Y), INR=X (USDINR), GC=F (Gold), ^INDIAVIX
"""

import asyncio
import sqlite3
from datetime import datetime
from pathlib import Path
from typing import Optional

import httpx
from app.core.config import get_settings
from app.core.logger import setup_logger

logger = setup_logger(__name__)


class GlobalMacroFeed:
    MACRO_SYMBOLS = {
        "DXY": "DX-Y.NYB",  # US Dollar Index
        "BRENT": "BZ=F",  # Brent Crude Oil
        "US10Y": "^TNX",  # US 10Y Treasury Yield
        "USDINR": "INR=X",  # USD/INR
        "GOLD": "GC=F",  # Gold Futures
        "VIX": "^INDIAVIX",  # India VIX
    }

    HEADERS = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept": "application/json",
    }

    def __init__(self):
        self.db_path = (
            Path(get_settings().sqlite_db_path).parent / "alternative_data.db"
        )
        self._init_db()

    def _init_db(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS macro_data (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                indicator TEXT NOT NULL,
                date TEXT NOT NULL,
                value REAL NOT NULL,
                change_pct REAL DEFAULT 0.0,
                UNIQUE(indicator, date)
            );
        """)
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_macro_ind_date ON macro_data(indicator, date);"
        )
        conn.commit()
        conn.close()

    async def _fetch_chart_data(
        self, ticker: str, range_str: str = "1mo"
    ) -> Optional[list[dict]]:
        """Direct async fetch from Yahoo Chart API without external libraries."""
        url = f"https://query1.finance.yahoo.com/v8/finance/chart/{ticker}"
        params = {"range": range_str, "interval": "1d"}

        try:
            async with httpx.AsyncClient(
                headers=self.HEADERS, timeout=15.0, follow_redirects=True
            ) as client:
                resp = await client.get(url, params=params)
                if resp.status_code != 200:
                    return None
                data = resp.json()
                result = data.get("chart", {}).get("result", [])
                if not result:
                    return None

                timestamps = result[0].get("timestamp", [])
                quotes = result[0].get("indicators", {}).get("quote", [{}])[0]
                closes = quotes.get("close", [])

                rows = []
                for ts, close in zip(timestamps, closes):
                    if ts and close is not None:
                        d_str = datetime.utcfromtimestamp(ts).strftime("%Y-%m-%d")
                        rows.append({"date": d_str, "close": float(close)})
                return rows
        except Exception as e:
            logger.debug(f"Macro fetch failed for {ticker}: {e}")
            return None

    async def refresh_all(self, days: int = 30) -> dict:
        conn = sqlite3.connect(self.db_path)
        total_saved = 0

        for indicator, ticker in self.MACRO_SYMBOLS.items():
            rows = await self._fetch_chart_data(ticker, range_str="1mo")
            if not rows:
                continue

            prev_val: Optional[float] = None
            for r in rows:
                try:
                    d = str(r["date"])
                    v = float(r["close"])
                    change_pct = (
                        ((v - prev_val) / prev_val * 100.0) if prev_val else 0.0
                    )
                    conn.execute(
                        """
                        INSERT OR REPLACE INTO macro_data (indicator, date, value, change_pct)
                        VALUES (?, ?, ?, ?)
                    """,
                        (indicator, d, v, round(change_pct, 4)),
                    )
                    prev_val = v
                    total_saved += 1
                except Exception:
                    continue

            await asyncio.sleep(0.3)

        conn.commit()
        conn.close()
        logger.info(f"Macro refresh saved: {total_saved} records")
        return {"saved": total_saved, "indicators": list(self.MACRO_SYMBOLS.keys())}

    def get_latest_regime(self) -> dict:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        result = {}
        for indicator in self.MACRO_SYMBOLS.keys():
            row = conn.execute(
                """
                SELECT value, change_pct, date FROM macro_data
                WHERE indicator=?
                ORDER BY date DESC LIMIT 1
            """,
                (indicator,),
            ).fetchone()
            if row:
                result[indicator] = {
                    "value": float(row["value"]),
                    "change_pct": float(row["change_pct"]),
                    "date": row["date"],
                }
        conn.close()

        if not result:
            return {"regime": "UNKNOWN", "macro_bias_score": 0.0, "details": {}}

        bias = 0.0
        if "DXY" in result:
            bias -= result["DXY"]["change_pct"] * 0.15
        if "USDINR" in result:
            bias -= result["USDINR"]["change_pct"] * 0.20
        if "BRENT" in result:
            bias -= result["BRENT"]["change_pct"] * 0.10
        if "US10Y" in result:
            bias -= result["US10Y"]["change_pct"] * 0.10
        if "VIX" in result:
            bias -= result["VIX"]["change_pct"] * 0.15

        bias = max(-1.0, min(1.0, bias))
        regime = "BULLISH" if bias > 0.3 else ("BEARISH" if bias < -0.3 else "NEUTRAL")

        return {
            "regime": regime,
            "macro_bias_score": round(bias, 3),
            "details": result,
        }


global_macro = GlobalMacroFeed()
