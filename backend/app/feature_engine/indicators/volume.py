import polars as pl
from ta.volume import (
    ChaikinMoneyFlowIndicator,
    MFIIndicator,
    OnBalanceVolumeIndicator,
    VolumeWeightedAveragePrice,
)

from app.core.config import load_yaml_config
from app.feature_engine.base import BaseFeatureCalculator


class VolumeFeatureCalculator(BaseFeatureCalculator):
    name = "volume"

    def __init__(self):
        cfg = load_yaml_config("feature_config.yaml")
        vol_cfg = cfg.get("indicators", {}).get("volume", {})
        self.volume_sma = vol_cfg.get("volume_sma", 20)
        self.mfi_window = vol_cfg.get("mfi", 14)
        self.cmf_window = vol_cfg.get("cmf", 20)

    def compute(self, df: pl.DataFrame) -> pl.DataFrame:
        pdf = df.to_pandas().copy()

        # VWAP
        vwap = VolumeWeightedAveragePrice(
            high=pdf["high"],
            low=pdf["low"],
            close=pdf["close"],
            volume=pdf["volume"],
            window=max(self.volume_sma, 14),
        )
        pdf["vwap"] = vwap.volume_weighted_average_price()
        pdf["price_vs_vwap"] = (pdf["close"] - pdf["vwap"]) / pdf["vwap"]

        pdf["volume_sma_20"] = pdf["volume"].rolling(self.volume_sma).mean()
        pdf["volume_ratio"] = pdf["volume"] / pdf["volume_sma_20"]

        pdf["obv"] = OnBalanceVolumeIndicator(
            close=pdf["close"],
            volume=pdf["volume"],
        ).on_balance_volume()

        pdf["mfi"] = MFIIndicator(
            high=pdf["high"],
            low=pdf["low"],
            close=pdf["close"],
            volume=pdf["volume"],
            window=self.mfi_window,
        ).money_flow_index()

        pdf["cmf"] = ChaikinMoneyFlowIndicator(
            high=pdf["high"],
            low=pdf["low"],
            close=pdf["close"],
            volume=pdf["volume"],
            window=self.cmf_window,
        ).chaikin_money_flow()

        return pl.from_pandas(pdf)
