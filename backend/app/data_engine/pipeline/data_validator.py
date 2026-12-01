# backend/app/data_engine/pipeline/data_validator.py

from datetime import datetime, time

import pytz

from app.core.logger import setup_logger

logger = setup_logger(__name__)

IST = pytz.timezone("Asia/Kolkata")
MARKET_OPEN = time(9, 15)
MARKET_CLOSE = time(15, 30)
MAX_PRICE_CHANGE_PCT = 20.0
MIN_VOLUME = 0


class DataValidator:
    def validate_daily_candles(self, symbol: str, candles: list[dict]) -> list[dict]:
        valid = []
        for candle in candles:
            if self._is_valid_candle(symbol, candle, is_intraday=False):
                valid.append(candle)
        logger.debug(f"{symbol} daily: {len(valid)}/{len(candles)} candles valid")
        return valid

    def validate_intraday_candles(
        self, symbol: str, interval: str, candles: list[dict]
    ) -> list[dict]:
        valid = []
        for candle in candles:
            if not self._is_valid_candle(symbol, candle, is_intraday=True):
                continue
            if not self._is_within_market_hours(candle.get("datetime", "")):
                continue
            valid.append(candle)
        logger.debug(f"{symbol} {interval}: {len(valid)}/{len(candles)} valid")
        return valid

    def _is_valid_candle(self, symbol: str, candle: dict, is_intraday: bool) -> bool:
        required = ["open", "high", "low", "close", "volume"]
        for field in required:
            if candle.get(field) is None:
                logger.warning(f"{symbol}: Missing {field} in candle")
                return False

        o = candle["open"]
        h = candle["high"]
        l = candle["low"]
        c = candle["close"]
        v = candle["volume"]

        # Basic OHLC validation
        if not (l <= o <= h and l <= c <= h):
            logger.warning(f"{symbol}: Invalid OHLC relationship {candle}")
            return False

        # No zero or negative prices
        if any(p <= 0 for p in [o, h, l, c]):
            logger.warning(f"{symbol}: Zero/negative price {candle}")
            return False

        # Volume validation
        if v < MIN_VOLUME:
            logger.warning(f"{symbol}: Invalid volume {v}")
            return False

        return True

    def _is_within_market_hours(self, dt_str: str) -> bool:
        try:
            dt = datetime.fromisoformat(dt_str)
            if dt.tzinfo is None:
                dt = IST.localize(dt)
            else:
                dt = dt.astimezone(IST)
            t = dt.time()
            return MARKET_OPEN <= t <= MARKET_CLOSE
        except Exception as e:
            logger.warning(f"Cannot parse datetime {dt_str}: {e}")
            return False


# Singleton
data_validator = DataValidator()
