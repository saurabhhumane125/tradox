# backend/app/data_engine/broker/upstox_quote.py
"""Upstox Market Quote LTP V3 — read-only live last price."""

from __future__ import annotations

from typing import Any

import httpx

from app.core.logger import setup_logger
from app.data_engine.broker.upstox_auth import upstox_auth
from app.data_engine.pipeline.universe_loader import universe_loader

logger = setup_logger(__name__)

LTP_URL = "https://api.upstox.com/v3/market-quote/ltp"


class UpstoxQuoteClient:
    def __init__(self, timeout: float = 10.0):
        self.timeout = timeout

    async def get_ltp(self, symbol: str) -> dict[str, Any]:
        symbol = symbol.strip().upper()
        out: dict[str, Any] = {
            "symbol": symbol,
            "instrument_key": None,
            "last_price": None,
            "cp": None,
            "volume": None,
            "ltq": None,
            "ok": False,
            "error": None,
        }

        if not upstox_auth.is_token_valid():
            upstox_auth.load_token_from_cache()
        if not upstox_auth.is_token_valid():
            out["error"] = "token_invalid"
            return out

        key = universe_loader.get_instrument_key(symbol)
        if not key:
            try:
                await universe_loader.load_instruments()
            except Exception as e:
                logger.debug(f"Universe auto-load in quote failed: {e}")
            key = universe_loader.get_instrument_key(symbol)

        if not key:
            out["error"] = "instrument_key_missing"
            return out
        out["instrument_key"] = key

        try:
            headers = upstox_auth.get_auth_headers()
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                resp = await client.get(
                    LTP_URL,
                    headers=headers,
                    params={"instrument_key": key},
                )
            if resp.status_code == 401:
                out["error"] = "unauthorized"
                return out
            if resp.status_code != 200:
                out["error"] = f"http_{resp.status_code}"
                logger.warning(f"LTP HTTP {resp.status_code} for {symbol}")
                return out

            payload = resp.json()
            data = payload.get("data") if isinstance(payload, dict) else None
            if not isinstance(data, dict) or not data:
                out["error"] = "malformed_response"
                return out

            quote = None
            if key in data and isinstance(data[key], dict):
                quote = data[key]
            else:
                for _k, v in data.items():
                    if isinstance(v, dict):
                        quote = v
                        break
            if not quote:
                out["error"] = "empty_quote"
                return out

            last = quote.get("last_price")
            if last is None and isinstance(quote.get("ltp"), (int, float)):
                last = quote["ltp"]
            cp = quote.get("cp")
            if cp is None and isinstance(quote.get("ohlc"), dict):
                cp = quote["ohlc"].get("close")
            vol = quote.get("volume")
            if vol is None:
                vol = quote.get("volume_traded")
            ltq = quote.get("ltq")

            if last is None:
                out["error"] = "no_last_price"
                return out

            out["last_price"] = float(last)
            out["cp"] = float(cp) if cp is not None else None
            out["volume"] = int(vol) if vol is not None else None
            out["ltq"] = int(ltq) if ltq is not None else None
            out["ok"] = True
            return out

        except httpx.TimeoutException:
            out["error"] = "timeout"
            return out
        except Exception as e:
            out["error"] = "network_or_parse"
            logger.debug(f"LTP fetch failed {symbol}: {e}")
            return out


upstox_quote = UpstoxQuoteClient()
