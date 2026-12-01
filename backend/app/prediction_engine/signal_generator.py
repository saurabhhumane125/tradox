# app/prediction_engine/signal_generator.py

from app.core.config import load_yaml_config
from app.core.logger import setup_logger

logger = setup_logger(__name__)


class SignalGenerator:
    def __init__(self):
        cfg = load_yaml_config("prediction_config.yaml")
        sig = cfg["signal"]
        self.min_up_prob = float(sig["min_up_probability"])
        self.min_down_prob = float(sig["min_down_probability"])
        self.min_move = float(sig["min_expected_move_pct"])
        self.cost_buffer = float(sig["cost_buffer_pct"])
        bt_cfg = load_yaml_config("backtest_config.yaml")
        self.allow_short = bool(bt_cfg["risk"]["allow_short"])

    def generate(
        self,
        direction_probs: dict,
        predicted_return: float,
        risk_level: str,
    ) -> str:
        up = float(direction_probs.get("up", 0.0))
        down = float(direction_probs.get("down", 0.0))

        net_move = abs(predicted_return) - self.cost_buffer

        if net_move < self.min_move:
            return "HOLD"

        if up >= self.min_up_prob and predicted_return > 0:
            if risk_level == "HIGH":
                return "HOLD"
            return "BUY"

        if self.allow_short and down >= self.min_down_prob and predicted_return < 0:
            if risk_level == "HIGH":
                return "HOLD"
            return "SELL"

        return "HOLD"


signal_generator = SignalGenerator()
