import polars as pl
from ta.trend import MACD, ADXIndicator, EMAIndicator, SMAIndicator

from app.core.config import load_yaml_config
from app.feature_engine.base import BaseFeatureCalculator


class TrendFeatureCalculator(BaseFeatureCalculator):
    name = "trend"

    def __init__(self):
        cfg = load_yaml_config("feature_config.yaml")
        trend_cfg = cfg.get("indicators", {}).get("trend", {})
        self.ema_periods = trend_cfg.get("ema", [9, 21, 50, 200])
        self.sma_periods = trend_cfg.get("sma", [20])
        self.macd_cfg = trend_cfg.get("macd", {"fast": 12, "slow": 26, "signal": 9})
        self.adx_window = trend_cfg.get("adx", 14)

    def compute(self, df: pl.DataFrame) -> pl.DataFrame:
        pdf = df.to_pandas().copy()

        for period in self.ema_periods:
            pdf[f"ema_{period}"] = EMAIndicator(
                close=pdf["close"], window=period
            ).ema_indicator()

        for period in self.sma_periods:
            pdf[f"sma_{period}"] = SMAIndicator(
                close=pdf["close"], window=period
            ).sma_indicator()

        macd = MACD(
            close=pdf["close"],
            window_fast=self.macd_cfg["fast"],
            window_slow=self.macd_cfg["slow"],
            window_sign=self.macd_cfg["signal"],
        )
        pdf["macd_line"] = macd.macd()
        pdf["macd_signal"] = macd.macd_signal()
        pdf["macd_hist"] = macd.macd_diff()

        adx = ADXIndicator(
            high=pdf["high"],
            low=pdf["low"],
            close=pdf["close"],
            window=self.adx_window,
        )
        pdf["adx"] = adx.adx()
        pdf["di_plus"] = adx.adx_pos()
        pdf["di_minus"] = adx.adx_neg()

        if "ema_21" in pdf.columns:
            pdf["price_vs_ema_21"] = (pdf["close"] - pdf["ema_21"]) / pdf["ema_21"]

        if "ema_9" in pdf.columns and "ema_21" in pdf.columns:
            diff = pdf["ema_9"] - pdf["ema_21"]
            prev_diff = diff.shift(1)
            pdf["ema_9_21_cross"] = 0
            pdf.loc[(prev_diff <= 0) & (diff > 0), "ema_9_21_cross"] = 1
            pdf.loc[(prev_diff >= 0) & (diff < 0), "ema_9_21_cross"] = -1

        return pl.from_pandas(pdf)
