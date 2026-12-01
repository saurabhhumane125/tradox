import numpy as np
import polars as pl

from app.core.config import load_yaml_config
from app.feature_engine.base import BaseFeatureCalculator


class CustomFeatureCalculator(BaseFeatureCalculator):
    name = "custom"

    def __init__(self):
        cfg = load_yaml_config("feature_config.yaml")
        custom_cfg = cfg.get("custom", {})
        self.return_windows = custom_cfg.get("return_windows", [1, 5, 10, 20])
        self.consec_window = custom_cfg.get("consec_window", 10)

    def compute(self, df: pl.DataFrame) -> pl.DataFrame:
        pdf = df.to_pandas().copy()

        for window in self.return_windows:
            pdf[f"log_return_{window}"] = np.log(
                pdf["close"] / pdf["close"].shift(window)
            )

        bar_range = (pdf["high"] - pdf["low"]).replace(0, np.nan)

        pdf["high_low_range"] = (pdf["high"] - pdf["low"]) / pdf["close"]
        pdf["body_ratio"] = (pdf["close"] - pdf["open"]).abs() / bar_range
        pdf["upper_shadow"] = (
            pdf["high"] - pdf[["open", "close"]].max(axis=1)
        ) / bar_range
        pdf["lower_shadow"] = (
            pdf[["open", "close"]].min(axis=1) - pdf["low"]
        ) / bar_range
        pdf["close_position"] = (pdf["close"] - pdf["low"]) / bar_range

        pdf["gap_pct"] = (pdf["open"] - pdf["close"].shift(1)) / pdf["close"].shift(1)

        green = (pdf["close"] > pdf["open"]).astype(int)
        red = (pdf["close"] < pdf["open"]).astype(int)

        consec_green = []
        consec_red = []
        g = 0
        r = 0

        for is_green, is_red in zip(green, red):
            if is_green:
                g += 1
            else:
                g = 0

            if is_red:
                r += 1
            else:
                r = 0

            consec_green.append(g)
            consec_red.append(r)

        pdf["consec_green"] = consec_green
        pdf["consec_red"] = consec_red

        return pl.from_pandas(pdf)
