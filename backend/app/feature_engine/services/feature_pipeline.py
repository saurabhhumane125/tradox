from typing import Sequence

import polars as pl

from app.core.config import load_yaml_config
from app.core.logger import setup_logger
from app.feature_engine.base import BaseFeatureCalculator
from app.feature_engine.feature_store import feature_store
from app.feature_engine.feature_validator import (
    FeatureValidator,
    ValidationResult,
)

logger = setup_logger(__name__)


class FeaturePipeline:
    """
    Orchestrates full feature generation for one symbol/timeframe.
    Chunk A version:
      - normalize schema
      - run calculators sequentially
      - validate
      - store
    """

    def __init__(self, calculators: Sequence[BaseFeatureCalculator] | None = None):
        self.config = load_yaml_config("feature_config.yaml")
        self.engine_cfg = self.config.get("engine", {})
        self.enabled_intervals = set(
            self.config.get("intervals", {}).get("enabled", [])
        )
        self.calculators = list(calculators or [])
        self.validator = FeatureValidator()

    def _ensure_interval_enabled(self, timeframe: str) -> None:
        if timeframe not in self.enabled_intervals:
            raise ValueError(f"timeframe not enabled: {timeframe}")

    def _normalize_schema(
        self, df: pl.DataFrame, symbol: str, timeframe: str
    ) -> pl.DataFrame:
        if df.is_empty():
            return df

        data = df.clone()

        if "datetime" in data.columns:
            data = data.with_columns(
                pl.col("datetime")
                .str.strptime(pl.Datetime, "%Y-%m-%d %H:%M:%S", strict=False)
                .alias("ts")
            )
        elif "date" in data.columns:
            data = data.with_columns(
                pl.col("date")
                .str.strptime(pl.Date, "%Y-%m-%d", strict=False)
                .cast(pl.Datetime)
                .alias("ts")
            )
        elif "ts" not in data.columns:
            raise ValueError("input dataframe must contain datetime or date column")

        numeric_cols = ["open", "high", "low", "close", "volume"]
        casts = []
        for col in numeric_cols:
            if col in data.columns:
                casts.append(pl.col(col).cast(pl.Float64))
        data = data.with_columns(casts)

        data = data.with_columns(
            [
                pl.lit(symbol.strip().upper()).alias("symbol"),
                pl.lit(timeframe).alias("timeframe"),
            ]
        )

        if "ts" in data.columns:
            data = data.sort("ts")

        return data

    def run_dataframe(
        self,
        symbol: str,
        timeframe: str,
        raw_df: pl.DataFrame,
        save_historical: bool = False,
    ) -> dict:
        self._ensure_interval_enabled(timeframe)

        df = self._normalize_schema(raw_df, symbol, timeframe)

        for calculator in self.calculators:
            df = calculator.run(df)

        df = self.validator.add_runtime_flags(df)
        validation: ValidationResult = self.validator.validate(df)

        if save_historical:
            feature_store.save_historical(symbol, timeframe, df)
        else:
            feature_store.set_latest(symbol, timeframe, df)

        return {
            "symbol": symbol.strip().upper(),
            "timeframe": timeframe,
            "rows": df.height,
            "cols": df.width,
            "is_valid": validation.is_valid,
            "issues": validation.issues,
            "stats": validation.stats,
        }

    def run_historical(self, symbol: str, timeframe: str, raw_df: pl.DataFrame) -> dict:
        return self.run_dataframe(
            symbol=symbol, timeframe=timeframe, raw_df=raw_df, save_historical=True
        )

    def run_live(self, symbol: str, timeframe: str, raw_df: pl.DataFrame) -> dict:
        return self.run_dataframe(
            symbol=symbol, timeframe=timeframe, raw_df=raw_df, save_historical=False
        )
