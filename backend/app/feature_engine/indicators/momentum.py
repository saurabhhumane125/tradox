import polars as pl
from ta.momentum import ROCIndicator, RSIIndicator, StochasticOscillator

from app.core.config import load_yaml_config
from app.feature_engine.base import BaseFeatureCalculator


class MomentumFeatureCalculator(BaseFeatureCalculator):
    name = "momentum"

    def __init__(self):
        cfg = load_yaml_config("feature_config.yaml")
        mom_cfg = cfg.get("indicators", {}).get("momentum", {})
        self.rsi_window = mom_cfg.get("rsi", 14)
        self.stoch_cfg = mom_cfg.get("stoch", {"window": 14, "smooth": 3})
        self.roc_periods = mom_cfg.get("roc", [10, 20])

    def compute(self, df: pl.DataFrame) -> pl.DataFrame:
        pdf = df.to_pandas().copy()

        rsi = RSIIndicator(close=pdf["close"], window=self.rsi_window).rsi()
        pdf["rsi"] = rsi

        pdf["rsi_zone"] = 1
        pdf.loc[pdf["rsi"] < 30, "rsi_zone"] = 0
        pdf.loc[pdf["rsi"] > 70, "rsi_zone"] = 2

        stoch = StochasticOscillator(
            high=pdf["high"],
            low=pdf["low"],
            close=pdf["close"],
            window=self.stoch_cfg["window"],
            smooth_window=self.stoch_cfg["smooth"],
        )
        pdf["stoch_k"] = stoch.stoch()
        pdf["stoch_d"] = stoch.stoch_signal()

        diff = pdf["stoch_k"] - pdf["stoch_d"]
        prev_diff = diff.shift(1)
        pdf["stoch_cross"] = 0
        pdf.loc[(prev_diff <= 0) & (diff > 0), "stoch_cross"] = 1
        pdf.loc[(prev_diff >= 0) & (diff < 0), "stoch_cross"] = -1

        for period in self.roc_periods:
            pdf[f"roc_{period}"] = ROCIndicator(close=pdf["close"], window=period).roc()

        return pl.from_pandas(pdf)
