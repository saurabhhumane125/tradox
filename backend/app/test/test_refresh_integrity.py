import ast
from datetime import datetime, timedelta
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


class RefreshIntegrityTests(unittest.IsolatedAsyncioTestCase):
    async def test_audit_waits_for_daily_coverage_through_target_date(self):
        import sqlite3
        import tempfile
        import polars as pl
        from datetime import date
        source = Path(__file__).parents[1] / "prediction_engine" / "prediction_auditor.py"
        tree = ast.parse(source.read_text(encoding="utf-8"))
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef))
        cls.body = [n for n in cls.body if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef))
                    and n.name in ("_init_db", "auto_resolve_matured_predictions")]
        ns = {"sqlite3": sqlite3, "date": date, "datetime": datetime,
              "ZoneInfo": ZoneInfo, "logger": Mock(), "matured_through": lambda _: "2026-10-13"}
        exec(compile(ast.Module(body=[cls], type_ignores=[]), str(source), "exec"), ns)
        old = pl.DataFrame({"date": ["2026-10-12"], "close": [100.]})
        db = SimpleNamespace(get_daily_candles=AsyncMock(return_value=old))
        substitutions = {
            "app.core.config": module("config", load_yaml_config=lambda _: {"audit": {"resolve_mode": "last_session_on_or_before", "stale_pending_days": 10000}}),
            "app.feature_engine.feature_store": module("features", feature_store=SimpleNamespace(load_historical=lambda *_: old)),
        }
        with tempfile.TemporaryDirectory() as tmp, patch.dict(sys.modules, substitutions):
            auditor = ns["PredictionAuditor"]()
            auditor.db_path = Path(tmp) / "audit.db"
            auditor.sqlite = db
            auditor.export_pivoted_csv = Mock()
            auditor._init_db()
            conn = sqlite3.connect(auditor.db_path)
            try:
                conn.execute("INSERT INTO swing_audits(created_at,prediction_date,target_date,horizon_days,symbol,start_price,predicted_direction,predicted_target,confidence_pct) VALUES ('2026-10-12','2026-10-12','2026-10-13',1,'TEST',100,'UP',102,60)")
                conn.commit()
            finally:
                conn.close()
            self.assertEqual((await auditor.auto_resolve_matured_predictions())["resolved"], 0)
            db.get_daily_candles.return_value = pl.DataFrame({"date": ["2026-10-12", "2026-10-13"], "close": [100., 103.]})
            self.assertEqual((await auditor.auto_resolve_matured_predictions())["resolved"], 1)

    async def test_intraday_refresh_fetches_yesterday_and_partial_today_again(self):
        from datetime import date
        from types import SimpleNamespace
        import asyncio
        source = Path(__file__).parents[1] / "data_engine" / "broker" / "upstox_historical.py"
        tree = ast.parse(source.read_text(encoding="utf-8"))
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef))
        method = next(n for n in cls.body if isinstance(n, ast.AsyncFunctionDef) and n.name == "_download_native")
        class FixedDate(date):
            @classmethod
            def today(cls):
                return cls(2026, 10, 13)
        namespace = {"date": FixedDate, "datetime": datetime, "timedelta": timedelta,
                     "asyncio": SimpleNamespace(sleep=AsyncMock()), "logger": Mock()}
        exec(compile(ast.Module(body=[method], type_ignores=[]), str(source), "exec"), namespace)
        for last in ("2026-10-12 15:29:00", "2026-10-13 11:00:00"):
            service = SimpleNamespace(
                _get_months=lambda: 8, _get_max_days=lambda _: 30, _rate_delay=0,
                db=SimpleNamespace(get_latest_intraday_datetime=AsyncMock(return_value=last)),
                _safe_date_chunks_range=Mock(return_value=[("2026-10-12", "2026-10-13")]),
                _fetch_raw=AsyncMock(return_value=[]),
            )
            await namespace["_download_native"](service, "TEST", "test-key", "1minute")
            service._fetch_raw.assert_awaited_once()
            self.assertEqual(service._safe_date_chunks_range.call_args.kwargs["from_date"], date(2026, 10, 12))

    async def test_renames_preserve_logical_symbols_and_require_verified_isin(self):
        db = SimpleNamespace(upsert_instrument=AsyncMock())
        stocks = {"universe": {"stocks": [{"symbol": s} for s in ["TATAMOTORS", "ZOMATO", "RELIANCE"]]}}
        replacements = {
            "app.core.config": module("config", get_settings=lambda: None, get_stocks_config=lambda: stocks),
            "app.core.logger": module("logger", setup_logger=lambda _: Mock()),
            "app.data_engine.storage.sqlite_handler": module("db", SQLiteHandler=lambda: db),
        }
        source = Path(__file__).parents[1] / "data_engine" / "pipeline" / "universe_loader.py"
        spec = importlib.util.spec_from_file_location("isolated_universe", source)
        loaded = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, replacements):
            spec.loader.exec_module(loaded)
        service = loaded.universe_loader
        instruments = [{"trading_symbol": s, "instrument_key": k, "segment": "NSE_EQ", "instrument_type": "EQ"} for s, k in [
            ("TMPV", "NSE_EQ|INE155A01022"), ("ETERNAL", "NSE_EQ|INE758T01015"), ("TMCV", "NSE_EQ|INE1TAE01010")]]
        await service._map_symbols(instruments)
        self.assertEqual(service.get_instrument_key("TATAMOTORS"), "NSE_EQ|INE155A01022")
        self.assertEqual(service.get_instrument_key("ZOMATO"), "NSE_EQ|INE758T01015")
        self.assertIsNone(service.get_instrument_key("TMCV"))
        self.assertEqual(service.get_stock_info("TATAMOTORS")["broker_symbol"], "TMPV")
        service._instrument_map.clear()
        await service._map_symbols([{**instruments[0], "instrument_key": "NSE_EQ|WRONG"}])
        self.assertIsNone(service.get_instrument_key("TATAMOTORS"))

    def test_today_audit_waits_for_eod_window_in_ist(self):
        # Load the policy alone, without initializing a production audit DB.
        source = Path(__file__).parents[1] / "prediction_engine" / "prediction_auditor.py"
        tree = ast.parse(source.read_text(encoding="utf-8"))
        function = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "matured_through")
        namespace = {"datetime": datetime, "timedelta": timedelta, "ZoneInfo": ZoneInfo}
        exec(compile(ast.Module(body=[function], type_ignores=[]), str(source), "exec"), namespace)
        cutoff = namespace["matured_through"]
        self.assertEqual(cutoff(datetime.fromisoformat("2026-10-12T15:59:59+05:30")), "2026-10-11")
        self.assertEqual(cutoff(datetime.fromisoformat("2026-10-12T16:00:00+05:30")), "2026-10-12")
        self.assertEqual(cutoff(datetime.fromisoformat("2026-10-12T08:00:00+00:00")), "2026-10-11")
