import polars as pl
from ta.volatility import AverageTrueRange, BollingerBands

from app.core.config import load_yaml_config
from app.feature_engine.base import BaseFeatureCalculator


class VolatilityFeatureCalculator(BaseFeatureCalculator):
    name = "volatility"

    def __init__(self):
        cfg = load_yaml_config("feature_config.yaml")
        vol_cfg = cfg.get("indicators", {}).get("volatility", {})
        self.atr_window = vol_cfg.get("atr", 14)
        self.bb_cfg = vol_cfg.get("bollinger", {"window": 20, "std": 2})

    def compute(self, df: pl.DataFrame) -> pl.DataFrame:
        pdf = df.to_pandas().copy()

        atr = AverageTrueRange(
            high=pdf["high"],
            low=pdf["low"],
            close=pdf["close"],
            window=self.atr_window,
        )
        pdf["atr"] = atr.average_true_range()
        pdf["atr_ratio"] = pdf["atr"] / pdf["close"]

        bb = BollingerBands(
            close=pdf["close"],
            window=self.bb_cfg["window"],
            window_dev=self.bb_cfg["std"],
        )
        pdf["bb_upper"] = bb.bollinger_hband()
        pdf["bb_lower"] = bb.bollinger_lband()
        pdf["bb_mid"] = bb.bollinger_mavg()
        pdf["bb_width"] = (pdf["bb_upper"] - pdf["bb_lower"]) / pdf["bb_mid"]
        pdf["bb_pct"] = (pdf["close"] - pdf["bb_lower"]) / (
            pdf["bb_upper"] - pdf["bb_lower"]
        )

        return pl.from_pandas(pdf)
