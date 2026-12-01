# app/prediction_engine/price_target.py

from app.core.config import load_yaml_config
from app.core.logger import setup_logger

logger = setup_logger(__name__)


class PriceTargetCalculator:
    def __init__(self):
        cfg = load_yaml_config("prediction_config.yaml")
        t = cfg["targets"]
        self.sl_mult = float(t["stop_loss_atr_mult"])
        self.t1_mult = float(t["target1_atr_mult"])
        self.t2_mult = float(t["target2_atr_mult"])
        self.bull_mult = float(t["bullish_atr_mult"])
        self.bear_mult = float(t["bearish_atr_mult"])
        self.ci_pct = float(t["confidence_interval_pct"])

    def calculate(
        self,
        current_price: float,
        predicted_return: float,
        atr: float,
        direction: str,
    ) -> dict:
        if atr <= 0:
            atr = current_price * 0.01

        target_price = round(current_price * (1 + predicted_return), 2)
        target_bullish = round(current_price + atr * self.bull_mult, 2)
        target_bearish = round(current_price - atr * self.bear_mult, 2)

        # 80% CI around target
        ci_half = current_price * (1 - self.ci_pct) * abs(predicted_return)
        confidence_range = [
            round(target_price - ci_half, 2),
            round(target_price + ci_half, 2),
        ]

        if direction == "up":
            stop_loss = round(current_price - atr * self.sl_mult, 2)
            target1 = round(current_price + atr * self.t1_mult, 2)
            target2 = round(current_price + atr * self.t2_mult, 2)
        elif direction == "down":
            stop_loss = round(current_price + atr * self.sl_mult, 2)
            target1 = round(current_price - atr * self.t1_mult, 2)
            target2 = round(current_price - atr * self.t2_mult, 2)
        else:
            stop_loss = round(current_price - atr * self.sl_mult, 2)
            target1 = round(current_price + atr * self.t1_mult, 2)
            target2 = round(current_price + atr * self.t2_mult, 2)

        risk = abs(current_price - stop_loss)
        reward = abs(target1 - current_price)
        risk_reward = round(reward / risk, 2) if risk > 0 else 0.0

        entry_zone = [
            round(current_price, 2),
            round(current_price + (atr * 0.1), 2),
        ]

        return {
            "target_price": target_price,
            "target_bullish": target_bullish,
            "target_bearish": target_bearish,
            "confidence_range": confidence_range,
            "stop_loss": stop_loss,
            "target1": target1,
            "target2": target2,
            "risk_reward": risk_reward,
            "entry_zone": entry_zone,
        }


price_target_calculator = PriceTargetCalculator()
