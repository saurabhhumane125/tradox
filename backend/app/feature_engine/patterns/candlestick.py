import numpy as np
import polars as pl

from app.core.config import load_yaml_config
from app.feature_engine.base import BaseFeatureCalculator


class CandlestickPatternCalculator(BaseFeatureCalculator):
    name = "candlestick_patterns"

    def __init__(self):
        cfg = load_yaml_config("feature_config.yaml")
        p = cfg.get("patterns", {})
        self.doji_body_ratio_max = p.get("doji_body_ratio_max", 0.1)
        self.hammer_lower_shadow_min = p.get("hammer_lower_shadow_min", 2.0)
        self.hammer_upper_shadow_max = p.get("hammer_upper_shadow_max", 0.5)
        self.star_upper_shadow_min = p.get("star_upper_shadow_min", 2.0)
        self.star_lower_shadow_max = p.get("star_lower_shadow_max", 0.5)

    def compute(self, df: pl.DataFrame) -> pl.DataFrame:
        pdf = df.to_pandas().copy()

        bar_range = (pdf["high"] - pdf["low"]).replace(0, np.nan)
        body = (pdf["close"] - pdf["open"]).abs()
        upper_shadow = pdf["high"] - pdf[["open", "close"]].max(axis=1)
        lower_shadow = pdf[["open", "close"]].min(axis=1) - pdf["low"]

        pdf["pattern_doji"] = ((body / bar_range) <= self.doji_body_ratio_max).astype(
            int
        )

        pdf["pattern_hammer"] = (
            (lower_shadow >= self.hammer_lower_shadow_min * body)
            & (upper_shadow <= self.hammer_upper_shadow_max * body)
            & (pdf["close"] >= pdf["open"])
        ).astype(int)

        pdf["pattern_shooting_star"] = (
            (upper_shadow >= self.star_upper_shadow_min * body)
            & (lower_shadow <= self.star_lower_shadow_max * body)
            & (pdf["close"] <= pdf["open"])
        ).astype(int)

        prev_open = pdf["open"].shift(1)
        prev_close = pdf["close"].shift(1)

        pdf["pattern_bullish_engulf"] = (
            (prev_close < prev_open)
            & (pdf["close"] > pdf["open"])
            & (pdf["open"] <= prev_close)
            & (pdf["close"] >= prev_open)
        ).astype(int)

        pdf["pattern_bearish_engulf"] = (
            (prev_close > prev_open)
            & (pdf["close"] < pdf["open"])
            & (pdf["open"] >= prev_close)
            & (pdf["close"] <= prev_open)
        ).astype(int)

        pdf["pattern_strength"] = (
            pdf["pattern_doji"]
            + pdf["pattern_hammer"]
            + pdf["pattern_bullish_engulf"]
            - pdf["pattern_shooting_star"]
            - pdf["pattern_bearish_engulf"]
        )

        return pl.from_pandas(pdf)
