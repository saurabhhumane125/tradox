# backend/app/data_engine/alternative/insider_trades.py
"""
NSE Insider Trading & SAST Promoter Disclosures Scraper.
Alpha Source: Cluster promoter buys are #1 mid-cap signal.
"""

import asyncio
import sqlite3
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Optional

import httpx
import polars as pl

from app.core.config import get_settings
from app.core.logger import setup_logger

logger = setup_logger(__name__)


class NSEInsiderScraper:
    NSE_BASE = "https://www.nseindia.com"
    PIT_ENDPOINT = "/api/corporates-pit"
    HEADERS = {
        "User-Agent": (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/120.0.0.0 Safari/537.36"
        ),
        "Accept": "application/json, text/plain, */*",
        "Accept-Language": "en-US,en;q=0.9",
        "Referer": "https://www.nseindia.com/companies-listing/corporate-filings-insider-trading",
    }

    def __init__(self):
        self.db_path = Path(get_settings().sqlite_db_path).parent / "alternative_data.db"
        self._init_db()

    def _init_db(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS insider_trades (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL,
                acquirer_name TEXT,
                acquirer_category TEXT,
                transaction_type TEXT,
                shares_qty INTEGER,
                value_inr REAL,
                acquisition_mode TEXT,
                broadcast_date TEXT,
                acquisition_date TEXT,
                created_at TEXT DEFAULT CURRENT_TIMESTAMP,
                UNIQUE(symbol, acquirer_name, acquisition_date, shares_qty, transaction_type)
            );
        """)
        conn.execute("CREATE INDEX IF NOT EXISTS idx_insider_symbol ON insider_trades(symbol, broadcast_date);")
        conn.commit()
        conn.close()

    async def _get_session_cookies(self, client: httpx.AsyncClient) -> bool:
        try:
            r = await client.get(f"{self.NSE_BASE}/", timeout=15.0)
            return r.status_code == 200
        except Exception as e:
            logger.debug(f"NSE cookie session failed: {e}")
            return False

    async def fetch_recent_disclosures(self, days: int = 7) -> list[dict]:
        to_dt = date.today()
        from_dt = to_dt - timedelta(days=days)
        params = {
            "index": "equities",
            "from_date": from_dt.strftime("%d-%m-%Y"),
            "to_date": to_dt.strftime("%d-%m-%Y"),
        }

        try:
            async with httpx.AsyncClient(headers=self.HEADERS, timeout=30.0, follow_redirects=True) as client:
                if not await self._get_session_cookies(client):
                    return []
                r = await client.get(f"{self.NSE_BASE}{self.PIT_ENDPOINT}", params=params)
                if r.status_code != 200:
                    logger.warning(f"NSE PIT returned {r.status_code}")
                    return []
                data = r.json()
                return data.get("data", [])
        except Exception as e:
            logger.error(f"NSE fetch error: {e}")
            return []

    def _parse_and_save(self, disclosures: list[dict]) -> int:
        if not disclosures:
            return 0
        conn = sqlite3.connect(self.db_path)
        saved = 0
        for d in disclosures:
            try:
                symbol = str(d.get("symbol", "")).upper().strip()
                if not symbol:
                    continue
                shares_qty_raw = str(d.get("secAcq", "0")).replace(",", "").strip() or "0"
                value_raw = str(d.get("secVal", "0")).replace(",", "").strip() or "0"
                
                conn.execute("""
                    INSERT OR IGNORE INTO insider_trades
                    (symbol, acquirer_name, acquirer_category, transaction_type,
                     shares_qty, value_inr, acquisition_mode,
                     broadcast_date, acquisition_date)
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    symbol,
                    str(d.get("acquirerName", "")),
                    str(d.get("personCategory", "")),
                    str(d.get("acqMode", "")),
                    int(float(shares_qty_raw)),
                    float(value_raw),
                    str(d.get("tdpTransactionType", "")),
                    str(d.get("date", "")),
                    str(d.get("acqfromDt", "")),
                ))
                saved += conn.total_changes
            except Exception as e:
                logger.debug(f"Insider parse skip: {e}")
        conn.commit()
        conn.close()
        return saved

    async def refresh(self, days: int = 7) -> dict:
        disclosures = await self.fetch_recent_disclosures(days=days)
        saved = self._parse_and_save(disclosures)
        logger.info(f"Insider refresh: fetched={len(disclosures)}, saved={saved}")
        return {"fetched": len(disclosures), "saved": saved}

    def get_symbol_signal(self, symbol: str, lookback_days: int = 30) -> dict:
        """
        Compute cluster-buy signal for a symbol.
        Returns: promoter_buy_score (0-1), insider_confidence, cluster_size
        """
        symbol = symbol.upper().strip()
        cutoff = (date.today() - timedelta(days=lookback_days)).strftime("%d-%b-%Y")

        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        rows = conn.execute("""
            SELECT * FROM insider_trades
            WHERE symbol=? AND broadcast_date >= ?
        """, (symbol, cutoff)).fetchall()
        conn.close()

        if not rows:
            return {
                "symbol": symbol,
                "cluster_size": 0,
                "promoter_buy_score": 0.0,
                "insider_confidence": 0.0,
                "total_buy_value_inr": 0.0,
                "total_sell_value_inr": 0.0,
                "signal": "NEUTRAL",
            }

        promoter_buys = 0
        insider_buys = 0
        total_buy_value = 0.0
        total_sell_value = 0.0
        unique_buyers = set()

        for r in rows:
            cat = str(r["acquirer_category"] or "").lower()
            txn = str(r["transaction_type"] or "").lower()
            val = float(r["value_inr"] or 0)
            acquirer = str(r["acquirer_name"] or "")

            if "buy" in txn or "acquisition" in txn:
                total_buy_value += val
                unique_buyers.add(acquirer)
                if "promoter" in cat:
                    promoter_buys += 1
                else:
                    insider_buys += 1
            elif "sell" in txn or "disposal" in txn:
                total_sell_value += val

        cluster_size = len(unique_buyers)
        net_value = total_buy_value - total_sell_value

        # Signal scoring (Fisher-normalized cluster strength)
        promoter_score = min(1.0, promoter_buys * 0.25)
        cluster_score = min(1.0, cluster_size / 4.0)
        value_score = 1.0 if net_value > 10_000_000 else (net_value / 10_000_000 if net_value > 0 else 0.0)

        promoter_buy_score = round((promoter_score * 0.5 + cluster_score * 0.3 + value_score * 0.2), 3)
        insider_confidence = round(min(1.0, (promoter_buys + insider_buys * 0.5) / 5.0), 3)

        signal = "STRONG_BUY" if promoter_buy_score > 0.6 else (
            "BUY" if promoter_buy_score > 0.3 else (
                "SELL" if total_sell_value > total_buy_value * 1.5 else "NEUTRAL"
            )
        )

        return {
            "symbol": symbol,
            "cluster_size": cluster_size,
            "promoter_buy_score": promoter_buy_score,
            "insider_confidence": insider_confidence,
            "total_buy_value_inr": round(total_buy_value, 2),
            "total_sell_value_inr": round(total_sell_value, 2),
            "signal": signal,
        }


insider_scraper = NSEInsiderScraper()