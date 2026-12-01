# backend/app/data_engine/broker/upstox_websocket.py

import asyncio
import json
from datetime import datetime
from typing import Any, Optional

import httpx
import pytz

from app.core.config import get_data_config, get_settings
from app.core.logger import setup_logger
from app.data_engine.broker.upstox_auth import upstox_auth
from app.data_engine.pipeline.universe_loader import universe_loader
from app.data_engine.storage.memory_buffer import memory_buffer

logger = setup_logger(__name__)

IST = pytz.timezone("Asia/Kolkata")


class UpstoxWebSocket:
    MARKET_DATA_FEED_URL = "https://api.upstox.com/v2/feed/market-data-feed/authorize"

    def __init__(self):
        self.settings = get_settings()
        self.data_config = get_data_config()
        self._ws: Any = None
        self._is_connected = False
        self._reconnect_attempts = 0
        self._max_reconnect = self.data_config["websocket"]["max_reconnect_attempts"]
        self._reconnect_delay = self.data_config["websocket"]["reconnect_delay_seconds"]
        self._subscribed_keys: list[str] = []
        self._price_callbacks: list = []
        self._candle_intervals = self.data_config["historical"]["intraday"][
            "all_intervals"
        ]

    def register_price_callback(self, callback):
        self._price_callbacks.append(callback)

    async def _get_ws_url(self) -> Optional[str]:
        try:
            async with httpx.AsyncClient(timeout=30.0) as client:
                response = await client.get(
                    self.MARKET_DATA_FEED_URL, headers=upstox_auth.get_auth_headers()
                )
                response.raise_for_status()
                data = response.json()
                return data.get("data", {}).get("authorized_redirect_uri")
        except Exception as e:
            logger.error(f"Failed to get WebSocket URL: {e}")
            return None

    async def connect(self, instrument_keys: list[str]):
        if not upstox_auth.is_token_valid():
            logger.error("Cannot connect WebSocket: No valid token")
            return

        self._subscribed_keys = instrument_keys
        ws_url = await self._get_ws_url()

        if not ws_url:
            logger.error("Failed to get authorized WebSocket URL")
            return

        try:
            import websockets

            logger.info(f"Connecting WebSocket for {len(instrument_keys)} instruments")

            async with websockets.connect(ws_url) as ws:
                self._ws = ws
                self._is_connected = True
                self._reconnect_attempts = 0
                logger.info("WebSocket connected successfully")

                await self._subscribe(ws, instrument_keys)
                asyncio.create_task(self._candle_close_timer())

                async for message in ws:
                    await self._handle_message(message)

        except Exception as e:
            self._is_connected = False
            logger.error(f"WebSocket error: {e}")
            await self._handle_reconnect(instrument_keys)

    async def _subscribe(self, ws, instrument_keys: list[str]):
        subscription = {
            "guid": "tradox-subscription",
            "method": "sub",
            "data": {"mode": "full", "instrumentKeys": instrument_keys},
        }
        await ws.send(json.dumps(subscription))
        logger.info(f"Subscribed to {len(instrument_keys)} instruments")

    async def _handle_message(self, message: Any):
        try:
            feed_response = self._parse_market_feed(message)
            if not feed_response:
                return

            for instrument_key, feed_data in feed_response.items():
                symbol = self._key_to_symbol(instrument_key)
                if not symbol:
                    continue

                ltp = float(feed_data.get("ltp", 0.0))
                volume = int(feed_data.get("volume", 0))
                now = datetime.now(IST)

                # Store dynamic L2 Market Depth in-memory
                depth = feed_data.get("depth", {})
                if depth:
                    memory_buffer.update_l2_depth(symbol, depth)

                # Update memory candles for all intervals
                for interval in self._candle_intervals:
                    buffer = memory_buffer.get_or_create(symbol, interval)
                    buffer.update_tick(ltp, volume, now)

                # Trigger real-time callbacks
                for callback in self._price_callbacks:
                    try:
                        await callback(symbol, ltp, feed_data)
                    except Exception as e:
                        logger.error(f"Callback error: {e}")

        except Exception as e:
            logger.error(f"Error handling WebSocket message: {e}")

    def _parse_market_feed(self, message: Any) -> Optional[dict]:
        """Parses Upstox binary Protobuf or fallback JSON feed including L2 Depth."""
        try:
            if isinstance(message, str):
                data = json.loads(message)
                return self._sanitize_json_feed(data.get("feeds", {}))

            # Dynamic import to bypass static linter checks if SDK is absent
            try:
                import importlib

                upstox_proto = importlib.import_module("upstox_api.api")
                feed_response = getattr(upstox_proto, "FeedResponse")()
                feed_response.ParseFromString(message)

                result = {}
                for key, val in feed_response.feeds.items():
                    ff = val.ff
                    bids = [
                        {"price": b.price, "quantity": b.quantity, "orders": b.orders}
                        for b in ff.marketFF.marketDepth.buy
                    ]
                    asks = [
                        {"price": a.price, "quantity": a.quantity, "orders": a.orders}
                        for a in ff.marketFF.marketDepth.sell
                    ]

                    result[key] = {
                        "ltp": ff.marketFF.ltpc.ltp,
                        "volume": ff.marketFF.ltpc.cp,
                        "depth": {"bids": bids[:5], "asks": asks[:5]},
                    }
                return result
            except Exception:
                # Text/JSON fallback
                text = message.decode("utf-8", errors="ignore")
                if text.startswith("{"):
                    data = json.loads(text)
                    return self._sanitize_json_feed(data.get("feeds", {}))
                return None
        except Exception as e:
            logger.debug(f"Feed message parse skipped: {e}")
            return None

    def _sanitize_json_feed(self, feeds: dict) -> dict:
        """Sanitizes raw JSON dict structures for consistent L2 processing."""
        result = {}
        for key, val in feeds.items():
            result[key] = {
                "ltp": val.get("ltp", 0.0),
                "volume": val.get("v", 0),
                "depth": {
                    "bids": val.get("bids", [])[:5],
                    "asks": val.get("asks", [])[:5],
                },
            }
        return result

    def _key_to_symbol(self, instrument_key: str) -> Optional[str]:
        symbols = universe_loader.get_symbols()
        for symbol in symbols:
            key = universe_loader.get_instrument_key(symbol)
            if key == instrument_key:
                return symbol
        return None

    async def _candle_close_timer(self):
        while self._is_connected:
            now = datetime.now(IST)
            seconds_to_next_minute = 60 - now.second
            await asyncio.sleep(seconds_to_next_minute)

            now = datetime.now(IST)
            symbols = universe_loader.get_symbols()
            for symbol in symbols:
                for interval in self._candle_intervals:
                    if self._should_close_candle(interval, now):
                        buffer = memory_buffer.get_or_create(symbol, interval)
                        closed = buffer.close_candle()
                        if closed:
                            logger.debug(
                                f"Closed {interval} candle: {symbol} @ {closed.close}"
                            )

    def _should_close_candle(self, interval: str, now: datetime) -> bool:
        minute = now.minute
        interval_map = {"1minute": 1, "5minute": 5, "15minute": 15, "30minute": 30}
        period = interval_map.get(interval, 1)
        return minute % period == 0

    async def _handle_reconnect(self, instrument_keys: list[str]):
        if self._reconnect_attempts >= self._max_reconnect:
            logger.error("Max reconnect attempts reached. WebSocket stopped.")
            return

        self._reconnect_attempts += 1
        delay = self._reconnect_delay * self._reconnect_attempts
        logger.info(f"Reconnecting in {delay}s (attempt {self._reconnect_attempts})")
        await asyncio.sleep(delay)
        await self.connect(instrument_keys)

    async def disconnect(self):
        self._is_connected = False
        if self._ws:
            await self._ws.close()
            logger.info("WebSocket disconnected")


# Singleton
upstox_websocket = UpstoxWebSocket()
