from functools import lru_cache

from app.core.config import load_yaml_config


class AgentConfig:
    def __init__(self):
        self.cfg = load_yaml_config("agent_config.yaml")

    def raw(self) -> dict:
        return self.cfg

    def enabled(self) -> bool:
        return bool(self.cfg["agent"]["enabled"])

    def mode(self) -> str:
        return str(self.cfg["agent"]["mode"])

    def loop_interval(self) -> int:
        return int(self.cfg["agent"]["loop_interval_seconds"])

    def active_timeframes(self) -> list[str]:
        return list(self.cfg["timeframes"]["active"])

    def timeframe_weight(self, tf: str) -> float:
        return float(self.cfg["timeframes"]["weights"].get(tf, 1.0))

    def min_confidence(self) -> float:
        return float(self.cfg["execution"]["min_signal_confidence"])

    def min_move_pct(self) -> float:
        return float(self.cfg["execution"]["min_expected_move_pct"])

    def cooldown_minutes(self) -> int:
        return int(self.cfg["execution"]["per_symbol_cooldown_minutes"])

    def require_confirmation(self) -> bool:
        return bool(self.cfg["execution"]["require_confirmation_semi_auto"])

    def risk_per_trade(self) -> float:
        return float(self.cfg["sizing"]["risk_per_trade_pct"])

    def max_position_pct(self) -> float:
        return float(self.cfg["sizing"]["max_position_pct"])

    def max_exposure_pct(self) -> float:
        return float(self.cfg["sizing"]["max_total_exposure_pct"])

    def trailing(self) -> dict:
        return self.cfg["trailing_sl"]

    def safety(self) -> dict:
        return self.cfg["safety"]

    def sector(self) -> dict:
        return self.cfg["sector"]

    def regime(self) -> dict:
        return self.cfg["regime"]

    def db_path(self) -> str:
        return self.cfg["storage"]["agent_db"]

    def log_every(self) -> bool:
        return bool(self.cfg["logging"]["log_every_decision"])

    def keep_days(self) -> int:
        return int(self.cfg["logging"]["keep_days"])


@lru_cache()
def get_agent_config() -> AgentConfig:
    return AgentConfig()
