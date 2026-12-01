"""Exercise real risk methods without touching portfolios or placing orders."""
import ast
from datetime import datetime, time
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import Mock


class ManualPositionLimitTests(unittest.TestCase):
    def setUp(self):
        source = Path(__file__).parents[1] / "paper_engine" / "risk_enforcer.py"
        tree = ast.parse(source.read_text(encoding="utf-8"))
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef))
        self.portfolios = SimpleNamespace(
            get_positions=Mock(return_value=[{}] * 100),
            snapshot=Mock(return_value={"equity": 100000}),
            get_cash=Mock(return_value=10000),
        )
        cfg = SimpleNamespace(max_open_positions=lambda: 5, max_position_pct=lambda: .1)
        connection = Mock()
        connection.execute.return_value.fetchone.return_value = None
        namespace = {"datetime": datetime, "time": time, "get_paper_config": lambda: cfg,
                     "portfolio_manager": self.portfolios,
                     "paper_storage": SimpleNamespace(get_conn=lambda: connection)}
        exec(compile(ast.Module(body=[cls], type_ignores=[]), str(source), "exec"), namespace)
        self.risk = namespace["RiskEnforcer"]()

    def test_manual_buys_are_allowed_beyond_five_positions(self):
        self.assertEqual(self.risk.check_all("manual", 100, 1, 120, skip_market_hours=True), (True, "OK"))
        self.portfolios.get_positions.assert_not_called()
        self.portfolios.get_cash.assert_called_once_with("manual")

    def test_other_portfolios_keep_their_configured_limit(self):
        self.portfolios.get_positions.return_value = [{}] * 5
        self.assertEqual(self.risk.check_max_positions("agent"), (False, "Max open positions reached (5)"))

    def test_cash_check_remains_in_force(self):
        self.portfolios.get_cash.return_value = 0
        allowed, reason = self.risk.check_all("manual", 100, 1, 120, skip_market_hours=True)
        self.assertFalse(allowed)
        self.assertIn("Insufficient cash", reason)

    def test_manual_position_sizing_and_daily_loss_caps_are_removed(self):
        self.portfolios.get_cash.return_value = 100000
        self.assertEqual(self.risk.check_all("manual", 20000, 1, 20020, skip_market_hours=True), (True, "OK"))
        self.assertEqual(self.risk.check_daily_loss("manual"), (True, "OK"))
        self.portfolios.snapshot.assert_not_called()

    def test_other_portfolios_keep_position_sizing_rules(self):
        allowed, reason = self.risk.check_position_size("agent", 20000, 1)
        self.assertFalse(allowed)
        self.assertIn("Position exceeds max size", reason)


if __name__ == "__main__":
    unittest.main()
