"""Read-only broker session candles. Never writes unfinished bars to model stores."""
import asyncio
from datetime import datetime
import math
import time
from urllib.parse import quote
from zoneinfo import ZoneInfo

import httpx

from app.data_engine.broker.upstox_auth import upstox_auth
from app.data_engine.broker.upstox_historical import upstox_historical
from app.data_engine.pipeline.universe_loader import universe_loader
from app.data_engine.services.market_price_service import market_price_service

IST = ZoneInfo("Asia/Kolkata")
INTERVALS = {"day": ("days", 1), "1minute": ("minutes", 1),
             "5minute": ("minutes", 5), "15minute": ("minutes", 15),
             "30minute": ("minutes", 30)}


class SessionMarketService:
    def __init__(self):
        self._cache = {}
        self._locks = {}
        self._requests = asyncio.Semaphore(4)

    async def snapshot(self, symbol: str, timeframe: str) -> dict:
        symbol = symbol.strip().upper()
        if timeframe not in INTERVALS:
            raise ValueError("Unsupported timeframe")
        instrument = universe_loader.get_instrument_key(symbol)
        if not instrument:
            raise LookupError("Symbol is not in the loaded universe")
        today = datetime.now(IST).date().isoformat()
        key = (symbol, timeframe)
        async with self._locks.setdefault(key, asyncio.Lock()):
            cached = self._cache.get(key)
            if cached and cached[1]["session_date"] == today and time.monotonic() - cached[0] < 15:
                return cached[1]
            if not upstox_auth.is_token_valid():
                upstox_auth.load_token_from_cache()
            if not upstox_auth.is_token_valid():
                raise PermissionError("Upstox authentication required")
            async with self._requests:
                candles_result, quote_result = await asyncio.gather(
                    self._fetch_candles(instrument, timeframe),
                    market_price_service.get_ltp(symbol), return_exceptions=True,
                )
            errors = []
            candles = []
            if isinstance(candles_result, Exception):
                errors.append("Session candles unavailable")
                # Retain last genuine broker snapshot with its original timestamp.
                if cached and cached[1]["session_date"] == today:
                    candles = cached[1]["candles"]
            else:
                field = "date" if timeframe == "day" else "datetime"
                candles = [c for c in candles_result if c[field][:10] == today]
            quote_ok = isinstance(quote_result, dict) and quote_result.get("ok")
            last_price = quote_result.get("last_price") if quote_ok else None
            if not isinstance(last_price, (int, float)) or not math.isfinite(last_price) or last_price <= 0:
                last_price = None
                errors.append("REST quote unavailable")
            now = datetime.now(IST).isoformat()
            result = {"symbol": symbol, "timeframe": timeframe, "session_date": today,
                      "broker_symbol": universe_loader.get_stock_info(symbol).get("broker_symbol", symbol),
                      "candles": candles, "last_price": last_price,
                      "price_source": "REST LTP" if last_price is not None else "unavailable",
                      "retrieved_at": now, "poll_seconds": 15, "errors": errors,
                      "candles_retrieved_at": cached[1].get("candles_retrieved_at") if isinstance(candles_result, Exception) and cached else now,
                      "partial_session": True}
            self._cache[key] = (time.monotonic(), result)
            return result

    async def _fetch_candles(self, instrument: str, timeframe: str) -> list[dict]:
        unit, interval = INTERVALS[timeframe]
        url = f"https://api.upstox.com/v3/historical-candle/intraday/{quote(instrument, safe='')}/{unit}/{interval}"
        async with httpx.AsyncClient(timeout=10) as client:
            response = await client.get(url, headers=upstox_auth.get_auth_headers())
        response.raise_for_status()
        payload = response.json()
        if payload.get("status") != "success":
            raise ValueError("Broker candle request failed")
        candles = upstox_historical._parse_candles(payload.get("data", {}).get("candles", []), timeframe)
        field = "date" if timeframe == "day" else "datetime"
        return sorted(candles, key=lambda c: c[field])


session_market_service = SessionMarketService()
