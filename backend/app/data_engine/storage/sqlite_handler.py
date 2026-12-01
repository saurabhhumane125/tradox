# backend/app/data_engine/storage/sqlite_handler.py

import sqlite3
from pathlib import Path
from typing import Optional

import aiosqlite
import polars as pl

from app.core.config import get_settings
from app.core.logger import setup_logger

logger = setup_logger(__name__)


class SQLiteHandler:
    def __init__(self):
        settings = get_settings()
        self.db_path = settings.sqlite_db_path
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)

    def init_db_sync(self):
        """Create all tables synchronously on startup."""
        conn = sqlite3.connect(self.db_path)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA cache_size=10000")
        conn.execute("PRAGMA foreign_keys=ON")

        conn.executescript("""
            CREATE TABLE IF NOT EXISTS daily_candles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL,
                date TEXT NOT NULL,
                open REAL NOT NULL,
                high REAL NOT NULL,
                low REAL NOT NULL,
                close REAL NOT NULL,
                volume INTEGER NOT NULL,
                created_at TEXT DEFAULT (datetime('now')),
                UNIQUE(symbol, date)
            );

            CREATE INDEX IF NOT EXISTS idx_daily_symbol_date
                ON daily_candles(symbol, date);

            CREATE TABLE IF NOT EXISTS intraday_candles (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL,
                interval TEXT NOT NULL,
                datetime TEXT NOT NULL,
                open REAL NOT NULL,
                high REAL NOT NULL,
                low REAL NOT NULL,
                close REAL NOT NULL,
                volume INTEGER NOT NULL,
                created_at TEXT DEFAULT (datetime('now')),
                UNIQUE(symbol, interval, datetime)
            );

            CREATE INDEX IF NOT EXISTS idx_intraday_symbol_interval_dt
                ON intraday_candles(symbol, interval, datetime);

            CREATE TABLE IF NOT EXISTS instruments (
                instrument_key TEXT PRIMARY KEY,
                symbol TEXT NOT NULL,
                exchange TEXT NOT NULL,
                name TEXT,
                lot_size INTEGER,
                tick_size REAL,
                updated_at TEXT DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS corporate_actions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL,
                action_type TEXT NOT NULL,
                ex_date TEXT NOT NULL,
                ratio REAL,
                amount REAL,
                applied INTEGER DEFAULT 0,
                created_at TEXT DEFAULT (datetime('now')),
                UNIQUE(symbol, action_type, ex_date)
            );

            CREATE TABLE IF NOT EXISTS data_download_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL,
                interval TEXT NOT NULL,
                from_date TEXT NOT NULL,
                to_date TEXT NOT NULL,
                candles_downloaded INTEGER,
                status TEXT,
                error_message TEXT,
                created_at TEXT DEFAULT (datetime('now'))
            );
        """)

        conn.commit()
        conn.close()
        logger.info("Database initialized successfully")

    async def upsert_daily_candles(self, symbol: str, candles: list[dict]) -> int:
        if not candles:
            return 0

        inserted = 0
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("PRAGMA journal_mode=WAL")
            for candle in candles:
                try:
                    await db.execute(
                        """INSERT OR REPLACE INTO daily_candles
                           (symbol, date, open, high, low, close, volume)
                           VALUES (?, ?, ?, ?, ?, ?, ?)""",
                        (
                            symbol,
                            candle["date"],
                            candle["open"],
                            candle["high"],
                            candle["low"],
                            candle["close"],
                            candle["volume"],
                        ),
                    )
                    inserted += 1
                except Exception as e:
                    logger.error(
                        f"Error inserting daily candle {symbol} "
                        f"{candle.get('date')}: {e}"
                    )
            await db.commit()
        return inserted

    async def upsert_intraday_candles(
        self, symbol: str, interval: str, candles: list[dict]
    ) -> int:
        if not candles:
            return 0

        inserted = 0
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute("PRAGMA journal_mode=WAL")
            for candle in candles:
                try:
                    await db.execute(
                        """INSERT OR REPLACE INTO intraday_candles
                           (symbol, interval, datetime, open, high, low, close, volume)
                           VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                        (
                            symbol,
                            interval,
                            candle["datetime"],
                            candle["open"],
                            candle["high"],
                            candle["low"],
                            candle["close"],
                            candle["volume"],
                        ),
                    )
                    inserted += 1
                except Exception as e:
                    logger.error(
                        f"Error inserting intraday candle {symbol} "
                        f"{interval} {candle.get('datetime')}: {e}"
                    )
            await db.commit()
        return inserted

    async def get_daily_candles(self, symbol: str, days: int = 30) -> pl.DataFrame:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                """SELECT date, open, high, low, close, volume
                   FROM daily_candles
                   WHERE symbol = ?
                   ORDER BY date DESC
                   LIMIT ?""",
                (symbol, days),
            )
            rows = await cursor.fetchall()

        if not rows:
            return pl.DataFrame()

        data = [dict(row) for row in rows]
        df = pl.DataFrame(data)
        return df.sort("date")

    async def get_intraday_candles(
        self, symbol: str, interval: str, days: int = 5
    ) -> pl.DataFrame:
        async with aiosqlite.connect(self.db_path) as db:
            db.row_factory = aiosqlite.Row
            cursor = await db.execute(
                """SELECT datetime, open, high, low, close, volume
                   FROM intraday_candles
                   WHERE symbol = ?
                   AND interval = ?
                   AND datetime >= datetime('now', ?)
                   ORDER BY datetime ASC""",
                (symbol, interval, f"-{days} days"),
            )
            rows = await cursor.fetchall()

        if not rows:
            return pl.DataFrame()

        data = [dict(row) for row in rows]
        return pl.DataFrame(data)

    async def get_latest_daily_date(self, symbol: str) -> Optional[str]:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                """SELECT MAX(date) FROM daily_candles
                   WHERE symbol = ?""",
                (symbol,),
            )
            row = await cursor.fetchone()
            return row[0] if row else None

    async def get_latest_intraday_datetime(
        self, symbol: str, interval: str
    ) -> Optional[str]:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                """SELECT MAX(datetime) FROM intraday_candles
                   WHERE symbol = ? AND interval = ?""",
                (symbol, interval),
            )
            row = await cursor.fetchone()
            return row[0] if row else None

    async def upsert_instrument(
        self,
        instrument_key: str,
        symbol: str,
        exchange: str,
        name: str,
        lot_size: int,
        tick_size: float,
    ):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """INSERT OR REPLACE INTO instruments
                   (instrument_key, symbol, exchange, name, lot_size, tick_size)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (instrument_key, symbol, exchange, name, lot_size, tick_size),
            )
            await db.commit()

    async def get_instrument_key(
        self, symbol: str, exchange: str = "NSE_EQ"
    ) -> Optional[str]:
        async with aiosqlite.connect(self.db_path) as db:
            cursor = await db.execute(
                """SELECT instrument_key FROM instruments
                   WHERE symbol = ? AND exchange = ?""",
                (symbol, exchange),
            )
            row = await cursor.fetchone()
            return row[0] if row else None

    async def log_download(
        self,
        symbol: str,
        interval: str,
        from_date: str,
        to_date: str,
        candles_downloaded: int,
        status: str,
        error_message: str = "",
    ):
        async with aiosqlite.connect(self.db_path) as db:
            await db.execute(
                """INSERT INTO data_download_log
                   (symbol, interval, from_date, to_date,
                    candles_downloaded, status, error_message)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    symbol,
                    interval,
                    from_date,
                    to_date,
                    candles_downloaded,
                    status,
                    error_message,
                ),
            )
            await db.commit()
