from functools import lru_cache

from app.core.config import load_yaml_config


class LiveConfig:
    def __init__(self):
        self.cfg = load_yaml_config("live_config.yaml")

    def raw(self) -> dict:
        return self.cfg

    def enabled(self) -> bool:
        return bool(self.cfg["live"]["enabled"])

    def dry_run(self) -> bool:
        return bool(self.cfg["live"]["dry_run"])

    def execution_mode(self) -> str:
        return str(self.cfg["live"]["execution_mode"])

    def broker(self) -> str:
        return str(self.cfg["live"]["broker"])

    def max_live_capital(self) -> float:
        return float(self.cfg["capital"]["max_live_capital"])

    def max_order_value(self) -> float:
        return float(self.cfg["order"]["max_order_value_inr"])

    def default_product(self) -> str:
        return str(self.cfg["order"]["default_product"])

    def default_variety(self) -> str:
        return str(self.cfg["order"]["default_variety"])

    def idempotency_ttl(self) -> int:
        return int(self.cfg["order"]["idempotency_ttl_seconds"])

    def rate_limit_rps(self) -> int:
        return int(self.cfg["order"]["rate_limit_per_second"])

    def request_timeout(self) -> int:
        return int(self.cfg["order"]["request_timeout_seconds"])

    def retry_count(self) -> int:
        return int(self.cfg["order"]["retry_count"])

    def retry_delay(self) -> float:
        return float(self.cfg["order"]["retry_delay_seconds"])

    def token_refresh_time(self) -> str:
        return str(self.cfg["token"]["refresh_time_ist"])

    def alert_on_token_failure(self) -> bool:
        return bool(self.cfg["token"]["alert_on_failure"])

    def positions_sync_interval(self) -> int:
        return int(self.cfg["sync"]["positions_interval_seconds"])

    def orders_sync_interval(self) -> int:
        return int(self.cfg["sync"]["orders_interval_seconds"])

    def reconcile_on_start(self) -> bool:
        return bool(self.cfg["sync"]["reconcile_on_start"])

    def block_if_gate_failed(self) -> bool:
        return bool(self.cfg["safety"]["block_if_gate_failed"])

    def require_first_trade_confirmation(self) -> bool:
        return bool(self.cfg["safety"]["require_confirmation_first_trade_of_day"])

    def block_on_kill_switch(self) -> bool:
        return bool(self.cfg["safety"]["block_on_kill_switch"])

    def db_path(self) -> str:
        return self.cfg["storage"]["live_db"]


@lru_cache()
def get_live_config() -> LiveConfig:
    return LiveConfig()
