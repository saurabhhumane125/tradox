"""Read-only session behavior with broker and service substitutes."""
import asyncio
from datetime import datetime
import importlib.util
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import AsyncMock, Mock, patch
from zoneinfo import ZoneInfo


def module(name, **values):
    result = ModuleType(name)
    result.__dict__.update(values)
    return result


class SessionMarketTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.auth = Mock()
        self.auth.is_token_valid.return_value = True
        self.quote = AsyncMock(return_value={"ok": True, "last_price": 101.5})
        self.parser = Mock(return_value=[])
        replacements = {
            "app.data_engine.broker.upstox_auth": module("auth", upstox_auth=self.auth),
            "app.data_engine.broker.upstox_historical": module("history", upstox_historical=SimpleNamespace(_parse_candles=self.parser)),
            "app.data_engine.pipeline.universe_loader": module("universe", universe_loader=SimpleNamespace(get_instrument_key=lambda s: "NSE_EQ|KEY" if s == "RELIANCE" else None, get_stock_info=lambda s: {"symbol": s})),
            "app.data_engine.services.market_price_service": module("price", market_price_service=SimpleNamespace(get_ltp=self.quote)),
        }
        source = Path(__file__).parents[1] / "data_engine" / "services" / "session_market_service.py"
        spec = importlib.util.spec_from_file_location("isolated_session", source)
        loaded = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, replacements):
            spec.loader.exec_module(loaded)
        self.service = loaded.SessionMarketService()
        self.today = datetime.now(ZoneInfo("Asia/Kolkata")).date().isoformat()
        self.bar = {"date": self.today, "open": 100, "high": 103, "low": 99, "close": 101, "volume": 50}

    async def test_concurrent_requests_share_one_fetch_and_exclude_other_sessions(self):
        self.service._fetch_candles = AsyncMock(return_value=[self.bar, {**self.bar, "date": "2000-01-01"}])
        a, b = await asyncio.gather(self.service.snapshot("reliance", "day"), self.service.snapshot("RELIANCE", "day"))
        self.assertIs(a, b)
        self.assertEqual(a["candles"], [self.bar])
        self.assertEqual(a["last_price"], 101.5)
        self.service._fetch_candles.assert_awaited_once()
        self.quote.assert_awaited_once()

    async def test_failed_refresh_retains_original_candle_timestamp_and_flags_error(self):
        self.service._fetch_candles = AsyncMock(return_value=[self.bar])
        first = await self.service.snapshot("RELIANCE", "day")
        self.service._cache[("RELIANCE", "day")] = (0, first)
        self.service._fetch_candles.side_effect = TimeoutError()
        self.quote.return_value = {"ok": False}
        result = await self.service.snapshot("RELIANCE", "day")
        self.assertEqual(result["candles"], [self.bar])
        self.assertEqual(result["candles_retrieved_at"], first["candles_retrieved_at"])
        self.assertEqual(len(result["errors"]), 2)
        self.assertIsNone(result["last_price"])

    async def test_rejects_invalid_symbol_timeframe_and_expired_auth_without_fetch(self):
        self.service._fetch_candles = AsyncMock()
        with self.assertRaises(LookupError):
            await self.service.snapshot("UNKNOWN", "day")
        with self.assertRaises(ValueError):
            await self.service.snapshot("RELIANCE", "invalid")
        self.auth.is_token_valid.return_value = False
        with self.assertRaises(PermissionError):
            await self.service.snapshot("RELIANCE", "day")
        self.service._fetch_candles.assert_not_awaited()


if __name__ == "__main__":
    unittest.main()
