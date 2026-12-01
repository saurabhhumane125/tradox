"""Exercise the existing order manager with fake owners; no real DB/trades."""
import ast
import unittest
import uuid
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from typing import Optional


class ManualFillTests(unittest.TestCase):
    def test_manual_fills_full_quantity_while_other_portfolios_keep_volume_model(self):
        source = Path(__file__).parents[1] / "paper_engine" / "order_manager.py"
        cls = next(n for n in ast.parse(source.read_text(encoding="utf-8")).body if isinstance(n, ast.ClassDef))
        execution = SimpleNamespace(apply_slippage=Mock(return_value=100), simulate_market_fill=Mock(return_value=(100, 1)))
        portfolio = Mock()
        namespace = {"uuid": uuid, "datetime": datetime, "get_paper_config": lambda: None,
            "portfolio_manager": portfolio, "execution_simulator": execution,
            "cost_simulator": SimpleNamespace(calculate=lambda side, turnover: 2),
            "risk_enforcer": SimpleNamespace(check_all=lambda *a, **k: (True, "OK")),
            "Order": lambda **kwargs: SimpleNamespace(**kwargs), "Trade": SimpleNamespace,
            "Optional": Optional, "logger": Mock()}
        exec(compile(ast.Module(body=[cls], type_ignores=[]), str(source), "exec"), namespace)
        engine = namespace["OrderManager"]()
        engine._get_current_price = Mock(return_value=100)
        engine._get_current_volume = Mock(return_value=1)
        engine._save_order = Mock()
        manual = engine.place_order("manual", "TCS", "BUY", 10000, skip_market_hours=True)
        self.assertEqual(manual["executed_qty"], 10000)
        self.assertEqual(manual["status"], "FILLED")
        execution.simulate_market_fill.assert_not_called()
        other = engine.place_order("agent", "TCS", "BUY", 10000, skip_market_hours=True)
        self.assertEqual(other["executed_qty"], 1)
        self.assertEqual(other["status"], "PARTIAL")
