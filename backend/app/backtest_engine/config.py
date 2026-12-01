from functools import lru_cache
from pathlib import Path

from app.core.config import load_yaml_config


class BacktestConfig:
    def __init__(self):
        self.cfg = load_yaml_config("backtest_config.yaml")

    def raw(self) -> dict:
        return self.cfg

    def initial_cash(self) -> float:
        return float(self.cfg["capital"]["initial_cash"])

    def slippage_pct(self) -> float:
        return float(self.cfg["execution"]["slippage_pct"])

    def brokerage_per_order(self) -> float:
        return float(self.cfg["execution"]["brokerage_per_order"])

    def use_indian_charges(self) -> bool:
        return bool(self.cfg["execution"]["use_indian_charges"])

    def max_open_positions(self) -> int:
        return int(self.cfg["risk"]["max_open_positions"])

    def max_position_pct(self) -> float:
        return float(self.cfg["risk"]["max_position_pct"])

    def risk_per_trade_pct(self) -> float:
        return float(self.cfg["risk"]["risk_per_trade_pct"])

    def min_expected_move_pct(self) -> float:
        return float(self.cfg["risk"]["min_expected_move_pct"])

    def allow_short(self) -> bool:
        return bool(self.cfg["risk"]["allow_short"])

    def costs(self) -> dict:
        return self.cfg["costs"]

    def strategy(self) -> dict:
        return self.cfg["strategy"]

    def output_dir(self) -> Path:
        path = Path(self.cfg["reporting"]["output_dir"])
        path.mkdir(parents=True, exist_ok=True)
        return path


@lru_cache()
def get_backtest_config() -> BacktestConfig:
    return BacktestConfig()
