from pathlib import Path

import polars as pl

from app.core.config import get_stocks_config
from app.core.logger import setup_logger
from app.model_engine.utils.model_config import get_model_config
from app.model_engine.utils.targets import TargetBuilder

logger = setup_logger(__name__)


class DatasetBuilder:
    def __init__(self):
        self.cfg = get_model_config()
        self.target_builder = TargetBuilder()
        stocks_cfg = get_stocks_config()["universe"]["stocks"]
        self.symbols = [str(x["symbol"]).strip().upper() for x in stocks_cfg]

    def feature_file_path(self, symbol: str, timeframe: str) -> Path:
        return self.cfg.feature_dir() / f"{symbol.upper()}_{timeframe}_features.parquet"

    def available_symbols(self, timeframe: str) -> list[str]:
        out = []
        for symbol in self.symbols:
            if self.feature_file_path(symbol, timeframe).exists():
                out.append(symbol)
        return out

    def load_feature_frame(self, symbol: str, timeframe: str) -> pl.DataFrame:
        path = self.feature_file_path(symbol, timeframe)
        if not path.exists():
            return pl.DataFrame()

        df = pl.read_parquet(path)
        if df.is_empty():
            return df

        ts_col = self.cfg.timestamp_column()
        if ts_col in df.columns and df[ts_col].dtype == pl.Utf8:
            df = df.with_columns(pl.col(ts_col).str.strptime(pl.Datetime, strict=False))

        if self.cfg.require_warmup_ready() and "warmup_ready" in df.columns:
            df = df.filter(pl.col("warmup_ready") == True)

        return df.sort(self.cfg.sort_column())

    def build_symbol_frame(self, symbol: str, timeframe: str) -> pl.DataFrame:
        df = self.load_feature_frame(symbol, timeframe)
        if df.is_empty():
            return pl.DataFrame()

        df = self.target_builder.add_targets(df, timeframe)

        min_rows = self.cfg.min_rows_per_symbol()
        if df.height < min_rows:
            logger.warning(
                f"Skipping {symbol} {timeframe}: rows={df.height} < {min_rows}"
            )
            return pl.DataFrame()

        return df

    def feature_columns(self, df: pl.DataFrame) -> list[str]:
        drop_cols = set(self.cfg.feature_drop())
        return [c for c in df.columns if c not in drop_cols]

    def build_timeframe_dataset(
        self, timeframe: str, save: bool = True
    ) -> tuple[pl.DataFrame, dict]:
        if timeframe not in self.cfg.allowed_timeframes():
            raise ValueError(f"timeframe not allowed: {timeframe}")

        frames = []
        missing = []
        used = []

        for symbol in self.symbols:
            frame = self.build_symbol_frame(symbol, timeframe)
            if frame.is_empty():
                missing.append(symbol)
                continue
            frames.append(frame)
            used.append(symbol)

        if not frames:
            return pl.DataFrame(), {
                "timeframe": timeframe,
                "symbols_used": 0,
                "symbols_missing_or_skipped": len(missing),
                "rows": 0,
                "cols": 0,
                "saved_path": None,
            }

        # Find common columns across all frames
        common_cols = set(frames[0].columns)
        for f in frames[1:]:
            common_cols &= set(f.columns)
        common_cols = sorted(common_cols)

        # Align all frames to common columns only
        aligned = [f.select(common_cols) for f in frames]
        dataset = pl.concat(aligned, how="vertical").sort(
            [self.cfg.sort_column(), "symbol"]
        )

        save_path = None
        if save:
            save_path = self.cfg.dataset_dir() / f"{timeframe}_dataset.parquet"
            dataset.write_parquet(save_path)

        meta = {
            "timeframe": timeframe,
            "symbols_used": len(used),
            "symbols_missing_or_skipped": len(missing),
            "rows": dataset.height,
            "cols": dataset.width,
            "feature_cols": len(self.feature_columns(dataset)),
            "saved_path": str(save_path) if save_path else None,
        }
        return dataset, meta

    def build_all(self, save: bool = True) -> dict:
        output = {}
        for timeframe in self.cfg.allowed_timeframes():
            _, meta = self.build_timeframe_dataset(timeframe, save=save)
            output[timeframe] = meta
        return output
