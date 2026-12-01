# backend/app/data_engine/storage/memory_buffer.py

import threading
from collections import deque
from dataclasses import dataclass
from datetime import datetime
from typing import Optional

from app.core.logger import setup_logger

logger = setup_logger(__name__)


@dataclass
class Candle:
    symbol: str
    interval: str
    datetime: str
    open: float
    high: float
    low: float
    close: float
    volume: int
    is_closed: bool = False


class StockBuffer:
    """Thread-safe ring buffer for a single stock + interval."""

    def __init__(self, symbol: str, interval: str, maxlen: int = 200):
        self.symbol = symbol
        self.interval = interval
        self._buffer: deque[Candle] = deque(maxlen=maxlen)
        self._lock = threading.Lock()
        self._current_candle: Optional[Candle] = None

    def update_tick(self, price: float, volume: int, tick_time: datetime):
        with self._lock:
            if self._current_candle is None:
                self._current_candle = Candle(
                    symbol=self.symbol,
                    interval=self.interval,
                    datetime=tick_time.isoformat(),
                    open=price,
                    high=price,
                    low=price,
                    close=price,
                    volume=volume,
                    is_closed=False,
                )
            else:
                self._current_candle.high = max(self._current_candle.high, price)
                self._current_candle.low = min(self._current_candle.low, price)
                self._current_candle.close = price
                self._current_candle.volume += volume

    def close_candle(self) -> Optional[Candle]:
        with self._lock:
            if self._current_candle is not None:
                self._current_candle.is_closed = True
                self._buffer.append(self._current_candle)
                closed = self._current_candle
                self._current_candle = None
                return closed
            return None

    def get_latest(self, n: int = 100) -> list[Candle]:
        with self._lock:
            candles = list(self._buffer)
            if self._current_candle:
                candles.append(self._current_candle)
            return candles[-n:]

    def get_current_candle(self) -> Optional[Candle]:
        with self._lock:
            return self._current_candle

    def size(self) -> int:
        with self._lock:
            return len(self._buffer)


class MemoryBuffer:
    """
    Central memory buffer for all stocks and intervals.
    Key: (symbol, interval) -> StockBuffer
    """

    def __init__(self):
        self._buffers: dict[tuple[str, str], StockBuffer] = {}
        self._lock = threading.Lock()

    def get_or_create(
        self, symbol: str, interval: str, maxlen: int = 200
    ) -> StockBuffer:
        key = (symbol, interval)
        with self._lock:
            if key not in self._buffers:
                self._buffers[key] = StockBuffer(symbol, interval, maxlen)
                logger.debug(f"Buffer created: {symbol} {interval}")
            return self._buffers[key]

    def get_latest_candles(
        self, symbol: str, interval: str, n: int = 100
    ) -> list[Candle]:
        key = (symbol, interval)
        if key not in self._buffers:
            return []
        return self._buffers[key].get_latest(n)

    def get_current_candle(self, symbol: str, interval: str) -> Optional[Candle]:
        key = (symbol, interval)
        if key not in self._buffers:
            return None
        return self._buffers[key].get_current_candle()

    def get_all_symbols(self) -> list[str]:
        with self._lock:
            return list({key[0] for key in self._buffers})

    def get_buffer_stats(self) -> dict:
        with self._lock:
            return {f"{k[0]}_{k[1]}": v.size() for k, v in self._buffers.items()}

    # Add this method inside your MemoryBuffer implementation class:
    def update_l2_depth(self, symbol: str, depth: dict):
        if not hasattr(self, "_l2_cache"):
            self._l2_cache = {}
        self._l2_cache[symbol.upper()] = depth

    def get_l2_depth(self, symbol: str) -> dict:
        if not hasattr(self, "_l2_cache"):
            return {}
        return self._l2_cache.get(symbol.upper(), {})


# Singleton instance
memory_buffer = MemoryBuffer()
