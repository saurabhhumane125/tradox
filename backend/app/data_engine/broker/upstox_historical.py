# backend/app/data_engine/broker/upstox_historical.py

import asyncio
from datetime import date, datetime, timedelta

import httpx
import polars as pl

from app.core.config import get_data_config, get_settings
from app.core.logger import setup_logger
from app.data_engine.broker.upstox_auth import upstox_auth
from app.data_engine.pipeline.data_validator import data_validator
from app.data_engine.pipeline.universe_loader import universe_loader
from app.data_engine.storage.sqlite_handler import SQLiteHandler

logger = setup_logger(__name__)


class UpstoxHistorical:
    BASE_URL = "https://api.upstox.com/v2"

    def __init__(self):
        self.settings = get_settings()
        self.data_config = get_data_config()
        self.db = SQLiteHandler()
        self._rate_delay = self.data_config["rate_limits"]["historical_delay_seconds"]
        self._batch_size = self.data_config["rate_limits"]["historical_batch_size"]

    def _get_native_intervals(self) -> list[str]:
        return self.data_config["historical"]["intraday"]["native_intervals"]

    def _get_derived_intervals(self) -> list[str]:
        return self.data_config["historical"]["intraday"]["derived_intervals"]

    def _get_max_days(self, interval: str) -> int:
        return self.data_config["historical"]["intraday"]["max_days_per_chunk"].get(
            interval, 30
        )

    def _get_months(self) -> int:
        return self.data_config["historical"]["intraday"]["months"]

    def _get_swing_years(self) -> int:
        return self.data_config["historical"]["swing"]["years"]

    def _safe_date_chunks(
        self, months: int, max_days_per_chunk: int
    ) -> list[tuple[str, str]]:
        """
        Generate safe non-overlapping date chunks.
        Always from_date < to_date.
        Anchored to UTC today to avoid timezone drift.
        """
        today = date.today()
        total_days = months * 30
        chunks = []

        chunk_end = today
        while total_days > 0:
            days_this_chunk = min(max_days_per_chunk, total_days)
            chunk_start = chunk_end - timedelta(days=days_this_chunk)

            # Hard guard: never invert dates
            if chunk_start >= chunk_end:
                break

            chunks.append(
                (chunk_start.strftime("%Y-%m-%d"), chunk_end.strftime("%Y-%m-%d"))
            )

            chunk_end = chunk_start - timedelta(days=1)
            total_days -= days_this_chunk

        return chunks

    def _safe_date_chunks_range(
        self, from_date: date, to_date: date, max_days: int
    ) -> list[tuple[str, str]]:
        """Generate chunks between two specific dates."""
        chunks = []
        chunk_end = to_date

        while chunk_end > from_date:
            chunk_start = max(chunk_end - timedelta(days=max_days), from_date)
            if chunk_start >= chunk_end:
                break
            chunks.append(
                (chunk_start.strftime("%Y-%m-%d"), chunk_end.strftime("%Y-%m-%d"))
            )
            chunk_end = chunk_start - timedelta(days=1)

        return chunks

    async def _fetch_raw(
        self, instrument_key: str, interval: str, from_date: str, to_date: str
    ) -> list[dict]:
        """
        Single Upstox historical candle API call.
        Only called with native intervals.
        """
        if not upstox_auth.is_token_valid():
            logger.error("No valid token")
            return []

        # Final date guard before API call
        if from_date >= to_date:
            logger.warning(f"Skipping invalid range: {from_date} >= {to_date}")
            return []

        url = (
            f"{self.BASE_URL}/historical-candle/"
            f"{instrument_key}/{interval}/{to_date}/{from_date}"
        )

        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.get(url, headers=upstox_auth.get_auth_headers())
                if response.status_code == 400:
                    logger.warning(
                        f"400 error {instrument_key} "
                        f"{interval} {from_date}-{to_date}: "
                        f"{response.text}"
                    )
                    return []

                response.raise_for_status()
                data = response.json()
                raw = data.get("data", {}).get("candles", [])
                return self._parse_candles(raw, interval)

        except Exception as e:
            logger.error(f"Fetch error {instrument_key} {interval}: {e}")
            return []

    def _parse_candles(self, raw: list, interval: str) -> list[dict]:
        """
        Upstox format: [timestamp, open, high, low, close, volume, oi]
        """
        parsed = []
        for c in raw:
            try:
                if len(c) < 6:
                    continue
                ts = str(c[0]).replace("Z", "+00:00")
                dt = datetime.fromisoformat(ts)
                # Convert to IST naive string
                from zoneinfo import ZoneInfo

                ist = ZoneInfo("Asia/Kolkata")
                dt_ist = dt.astimezone(ist)

                if interval == "day":
                    parsed.append(
                        {
                            "date": dt_ist.strftime("%Y-%m-%d"),
                            "open": float(c[1]),
                            "high": float(c[2]),
                            "low": float(c[3]),
                            "close": float(c[4]),
                            "volume": int(c[5]),
                        }
                    )
                else:
                    parsed.append(
                        {
                            "datetime": dt_ist.strftime("%Y-%m-%d %H:%M:%S"),
                            "open": float(c[1]),
                            "high": float(c[2]),
                            "low": float(c[3]),
                            "close": float(c[4]),
                            "volume": int(c[5]),
                        }
                    )
            except Exception as e:
                logger.debug(f"Candle parse error: {e}")
        return parsed

    def _aggregate_to_derived(
        self, candles_1m: list[dict], target_interval: str
    ) -> list[dict]:
        """
        Aggregate 1minute candles into derived intervals.
        target_interval: '5minute' or '15minute'
        Reads period from config derived map.
        """
        derived_map = {
            "5minute": 5,
            "15minute": 15,
        }

        period = derived_map.get(target_interval)
        if not period:
            logger.error(f"Unknown derived interval: {target_interval}")
            return []

        if not candles_1m:
            return []

        try:
            df = pl.DataFrame(candles_1m)
            df = df.with_columns(
                pl.col("datetime")
                .str.strptime(pl.Datetime, "%Y-%m-%d %H:%M:%S")
                .alias("datetime")
            )

            df = df.sort("datetime")

            # Polars group_by_dynamic resampling
            agg = df.group_by_dynamic(
                "datetime", every=f"{period}m", closed="left", label="left"
            ).agg(
                [
                    pl.col("open").first().alias("open"),
                    pl.col("high").max().alias("high"),
                    pl.col("low").min().alias("low"),
                    pl.col("close").last().alias("close"),
                    pl.col("volume").sum().alias("volume"),
                ]
            )

            agg = agg.sort("datetime")
            agg = agg.with_columns(
                pl.col("datetime").dt.strftime("%Y-%m-%d %H:%M:%S").alias("datetime")
            )

            return agg.to_dicts()

        except Exception as e:
            logger.error(f"Aggregation error ({target_interval}): {e}")
            return []

    async def download_daily_history(self, symbol: str, instrument_key: str) -> int:
        years = self._get_swing_years()
        today = date.today()
        from_date = (today - timedelta(days=years * 365)).strftime("%Y-%m-%d")
        to_date = today.strftime("%Y-%m-%d")

        logger.info(f"Daily download: {symbol} {from_date} to {to_date}")

        candles = await self._fetch_raw(instrument_key, "day", from_date, to_date)
        if not candles:
            return 0

        valid = data_validator.validate_daily_candles(symbol, candles)
        inserted = await self.db.upsert_daily_candles(symbol, valid)
        await self.db.log_download(
            symbol, "day", from_date, to_date, inserted, "success"
        )
        logger.info(f"{symbol} daily: {inserted} candles")
        return inserted

    async def download_intraday_history(
        self, symbol: str, instrument_key: str, interval: str
    ) -> int:
        """
        Download native interval OR derive from 1minute.
        """
        native = self._get_native_intervals()
        derived = self._get_derived_intervals()

        if interval in native:
            return await self._download_native(symbol, instrument_key, interval)
        elif interval in derived:
            return await self._download_derived(symbol, instrument_key, interval)
        else:
            logger.error(f"Interval {interval} not in native or derived config")
            return 0

    async def _download_native(
        self, symbol: str, instrument_key: str, interval: str
    ) -> int:
        months = self._get_months()
        max_days = self._get_max_days(interval)

        # Check what we already have
        last_saved = await self.db.get_latest_intraday_datetime(symbol, interval)

        today = date.today()

        if last_saved:
            # Incremental: only fetch from last saved date
            last_date = datetime.strptime(last_saved[:10], "%Y-%m-%d").date()
            days_missing = (today - last_date).days
            if days_missing < 0:
                logger.warning(f"{symbol} {interval}: stored timestamp is in the future")
                return 0
            # Only fetch missing period
            chunks = self._safe_date_chunks_range(
                # Re-fetch the boundary day, including today's potentially
                # incomplete session. Yesterday's data is not current today.
                from_date=min(last_date, today - timedelta(days=1)),
                to_date=today, max_days=max_days
            )
        else:
            # Full download first time
            chunks = self._safe_date_chunks(months, max_days)

        total = 0
        for from_date, to_date in chunks:
            candles = await self._fetch_raw(
                instrument_key, interval, from_date, to_date
            )
            if candles:
                valid = data_validator.validate_intraday_candles(
                    symbol, interval, candles
                )
                inserted = await self.db.upsert_intraday_candles(
                    symbol, interval, valid
                )
                total += inserted
            await asyncio.sleep(self._rate_delay)

        logger.info(f"{symbol} {interval}: {total} new candles")
        return total

    async def _download_derived(
        self, symbol: str, instrument_key: str, interval: str
    ) -> int:
        """
        Build derived interval from already-stored 1minute data.
        """
        # Fetch stored 1minute data
        df = await self.db.get_intraday_candles(
            symbol, "1minute", days=self._get_months() * 30
        )

        if df.is_empty():
            logger.warning(f"{symbol}: No 1minute data to derive {interval} from")
            return 0

        candles_1m = df.to_dicts()
        derived = self._aggregate_to_derived(candles_1m, interval)

        if not derived:
            return 0

        valid = data_validator.validate_intraday_candles(symbol, interval, derived)
        inserted = await self.db.upsert_intraday_candles(symbol, interval, valid)
        logger.info(f"{symbol} {interval} derived: {inserted} candles")
        return inserted

    async def download_all_historical(self, symbols: list[str]):
        """
        Full pipeline for all symbols.
        Order: daily → 1minute → 30minute → derive 5m/15m
        """
        native = self._get_native_intervals()
        derived = self._get_derived_intervals()

        logger.info(f"Starting full historical download: {len(symbols)} stocks")

        for i in range(0, len(symbols), self._batch_size):
            batch = symbols[i : i + self._batch_size]
            logger.info(f"Batch {i // self._batch_size + 1}: {batch}")

            for symbol in batch:
                key = universe_loader.get_instrument_key(symbol)
                if not key:
                    logger.warning(f"No key for {symbol}, skipping")
                    continue

                # Daily
                await self.download_daily_history(symbol, key)
                await asyncio.sleep(self._rate_delay)

                # Native intraday (1minute, 30minute)
                for interval in native:
                    if interval == "day":
                        continue
                    await self.download_intraday_history(symbol, key, interval)
                    await asyncio.sleep(self._rate_delay)

                # Derived (5minute, 15minute from 1minute)
                for interval in derived:
                    await self.download_intraday_history(symbol, key, interval)
                    await asyncio.sleep(self._rate_delay)

            await asyncio.sleep(2.0)

        logger.info("Historical download complete")


# Singleton
upstox_historical = UpstoxHistorical()
