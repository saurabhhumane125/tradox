from dataclasses import dataclass, field
from typing import Any

import polars as pl

from app.core.config import load_yaml_config
from app.core.logger import setup_logger

logger = setup_logger(__name__)


@dataclass
class ValidationResult:
    is_valid: bool
    issues: list[str] = field(default_factory=list)
    stats: dict[str, Any] = field(default_factory=dict)


class FeatureValidator:
    """
    Validates raw/feature dataframe before store/use.
    Does not mutate business data beyond optional helper columns.
    """

    def __init__(self):
        self.config = load_yaml_config("feature_config.yaml")
        self.validation_cfg = self.config.get("validation", {})
        self.engine_cfg = self.config.get("engine", {})

    def validate(self, df: pl.DataFrame) -> ValidationResult:
        issues: list[str] = []
        stats: dict[str, Any] = {
            "rows": df.height,
            "cols": df.width,
        }

        if df.is_empty():
            issues.append("dataframe is empty")
            return ValidationResult(False, issues, stats)

        required = ["open", "high", "low", "close", "volume"]
        missing = [c for c in required if c not in df.columns]
        if missing:
            issues.append(f"missing required columns: {missing}")

        if "close" in df.columns:
            close_min = float(self.validation_cfg.get("close_min", 0))
            bad_close = df.filter(pl.col("close") <= close_min).height
            if bad_close > 0:
                issues.append(f"invalid close rows: {bad_close}")
                stats["bad_close_rows"] = bad_close

        if "volume" in df.columns:
            volume_min = float(self.validation_cfg.get("volume_min", 0))
            bad_vol = df.filter(pl.col("volume") < volume_min).height
            if bad_vol > 0:
                issues.append(f"invalid volume rows: {bad_vol}")
                stats["bad_volume_rows"] = bad_vol

        # OHLC relationship
        if all(c in df.columns for c in ["open", "high", "low", "close"]):
            bad_ohlc = df.filter(
                ~(
                    (pl.col("low") <= pl.col("open"))
                    & (pl.col("open") <= pl.col("high"))
                    & (pl.col("low") <= pl.col("close"))
                    & (pl.col("close") <= pl.col("high"))
                )
            ).height
            if bad_ohlc > 0:
                issues.append(f"invalid OHLC rows: {bad_ohlc}")
                stats["bad_ohlc_rows"] = bad_ohlc

        # NaN / Inf checks only for numeric columns
        numeric_cols = [
            c for c, dtype in zip(df.columns, df.dtypes) if dtype.is_numeric()
        ]
        nan_inf_total = 0
        for col in numeric_cols:
            bad = df.filter(pl.col(col).is_nan() | pl.col(col).is_infinite()).height
            nan_inf_total += bad
        if nan_inf_total > 0:
            issues.append(f"nan/inf numeric cells: {nan_inf_total}")
            stats["nan_inf_numeric_cells"] = nan_inf_total

        # RSI range check if present later
        rsi_cols = [c for c in df.columns if c.lower().startswith("rsi")]
        rsi_min = float(self.validation_cfg.get("rsi_min", 0))
        rsi_max = float(self.validation_cfg.get("rsi_max", 100))
        for col in rsi_cols:
            bad = df.filter((pl.col(col) < rsi_min) | (pl.col(col) > rsi_max)).height
            if bad > 0:
                issues.append(f"{col} out-of-range rows: {bad}")
                stats[f"{col}_bad_rows"] = bad

        warmup_rows = int(self.engine_cfg.get("warmup_rows", 250))
        stats["warmup_ready"] = df.height >= warmup_rows

        is_valid = len(issues) == 0
        return ValidationResult(is_valid=is_valid, issues=issues, stats=stats)

    def add_runtime_flags(self, df: pl.DataFrame) -> pl.DataFrame:
        warmup_rows = int(self.engine_cfg.get("warmup_rows", 250))
        return df.with_columns([pl.lit(df.height >= warmup_rows).alias("warmup_ready")])
