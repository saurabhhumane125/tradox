from dataclasses import dataclass

import polars as pl

from app.model_engine.utils.model_config import get_model_config


@dataclass
class TimeSplit:
    split_id: int
    train_idx: list[int]
    valid_idx: list[int]
    train_end_ts: str
    valid_start_ts: str
    valid_end_ts: str


class WalkForwardSplitter:
    def __init__(self):
        self.cfg = get_model_config()

    def generate(self, df: pl.DataFrame) -> list[TimeSplit]:
        ts_col = self.cfg.timestamp_column()
        n_splits = self.cfg.n_splits()
        min_train_rows = self.cfg.min_train_rows()

        if "target_end_ts" not in df.columns:
            raise ValueError("Rebuild dataset with label maturity timestamps before validation")
        # Indices must address the caller's frame, including unsorted panel data.
        data = df.with_row_index("row_id").sort(ts_col)

        unique_ts = data.select(ts_col).unique().sort(ts_col).to_series().to_list()

        if len(unique_ts) < (n_splits + 1):
            return []

        step = max(1, len(unique_ts) // (n_splits + 1))
        splits: list[TimeSplit] = []

        for i in range(1, n_splits + 1):
            train_end_pos = i * step
            valid_end_pos = min((i + 1) * step, len(unique_ts))

            if train_end_pos >= len(unique_ts):
                break

            train_end_ts = unique_ts[train_end_pos - 1]
            valid_start_ts = unique_ts[train_end_pos]
            valid_end_ts = unique_ts[valid_end_pos - 1]

            train_rows = data.filter(
                (pl.col(ts_col) <= train_end_ts)
                & (pl.col("target_end_ts") < valid_start_ts)
            )["row_id"].to_list()
            valid_rows = data.filter(
                (pl.col(ts_col) > train_end_ts) & (pl.col(ts_col) <= valid_end_ts)
            )["row_id"].to_list()

            if len(train_rows) < min_train_rows or len(valid_rows) == 0:
                continue

            splits.append(
                TimeSplit(
                    split_id=i,
                    train_idx=train_rows,
                    valid_idx=valid_rows,
                    train_end_ts=str(train_end_ts),
                    valid_start_ts=str(valid_start_ts),
                    valid_end_ts=str(valid_end_ts),
                )
            )

        return splits
