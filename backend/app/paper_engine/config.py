from functools import lru_cache
from pathlib import Path

from app.core.config import load_yaml_config


class PaperConfig:
    def __init__(self):
        self.cfg = load_yaml_config("paper_config.yaml")

    def raw(self) -> dict:
        return self.cfg

    def initial_cash(self, portfolio: str) -> float:
        key = f"{portfolio}_initial_cash"
        return float(self.cfg["capital"][key])

    def slippage_pct(self) -> float:
        return float(self.cfg["execution"]["slippage_pct"])

    def brokerage(self) -> float:
        return float(self.cfg["execution"]["brokerage_per_order"])

    def use_indian_charges(self) -> bool:
        return bool(self.cfg["execution"]["use_indian_charges"])

    def partial_fill_ratio(self) -> float:
        return float(self.cfg["execution"]["partial_fill_volume_ratio"])

    def costs(self) -> dict:
        return self.cfg["costs"]

    def max_open_positions(self) -> int:
        return int(self.cfg["risk"]["max_open_positions"])

    def max_position_pct(self) -> float:
        return float(self.cfg["risk"]["max_position_pct"])

    def max_daily_loss_pct(self) -> float:
        return float(self.cfg["risk"]["max_daily_loss_pct"])

    def risk_per_trade_pct(self) -> float:
        return float(self.cfg["risk"]["risk_per_trade_pct"])

    def min_expected_move_pct(self) -> float:
        return float(self.cfg["risk"]["min_expected_move_pct"])

    def no_trade_first_minutes(self) -> int:
        return int(self.cfg["market_rules"]["no_trade_first_minutes"])

    def no_trade_last_minutes(self) -> int:
        return int(self.cfg["market_rules"]["no_trade_last_minutes"])

    def market_open(self) -> str:
        return self.cfg["market_rules"]["open_time"]

    def market_close(self) -> str:
        return self.cfg["market_rules"]["close_time"]

    def timezone(self) -> str:
        return self.cfg["market_rules"]["timezone"]

    def db_path(self) -> str:
        return self.cfg["storage"]["db_path"]

    def export_dir(self) -> Path:
        p = Path(self.cfg["reporting"]["export_dir"])
        p.mkdir(parents=True, exist_ok=True)
        return p

    def agent_enabled(self) -> bool:
        return bool(self.cfg["agent"]["enable_agent_trading"])

    def agent_requires_confirmation(self) -> bool:
        return bool(self.cfg["agent"]["require_confirmation"])


@lru_cache()
def get_paper_config() -> PaperConfig:
    return PaperConfig()
