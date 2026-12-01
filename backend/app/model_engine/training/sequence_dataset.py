from pathlib import Path

import numpy as np
import polars as pl

from app.core.logger import setup_logger
from app.model_engine.utils.model_config import get_model_config
from app.model_engine.utils.targets import TargetBuilder

logger = setup_logger(__name__)


class SequenceDatasetBuilder:
    """
    Constructs 3D sequence arrays for PyTorch GRU/LSTM models.
    Window size: 60 bars.
    """

    def __init__(self, sequence_length: int = 60):
        self.cfg = get_model_config()
        self.seq_len = sequence_length
        self.target_builder = TargetBuilder()
        self.feature_dir = self.cfg.feature_dir()
        self.output_dir = Path("D:/tradox/models/datasets/sequences")
        self.output_dir.mkdir(parents=True, exist_ok=True)

    def _feature_cols(self, df: pl.DataFrame) -> list[str]:
        drop = set(self.cfg.feature_drop())
        return [
            c
            for c in df.columns
            if c not in drop
            and df[c].dtype not in (pl.Utf8, pl.Categorical, pl.Boolean)
        ]

    def build_timeframe_sequences(self, tf: str) -> dict:
        files = list(self.feature_dir.glob(f"*_{tf}_features.parquet"))
        if not files:
            return {"tf": tf, "ok": False, "reason": "no feature parquets found"}

        X_list, y_cls_list, y_reg_list = [], [], []
        timestamps, label_end_timestamps = [], []
        feature_names = None

        for p in files:
            df = pl.read_parquet(p)
            if df.is_empty():
                continue

            sort_col = (
                "ts"
                if "ts" in df.columns
                else ("date" if "date" in df.columns else df.columns[0])
            )
            df = df.sort(sort_col)

            # Add targets dynamically
            df = self.target_builder.add_targets(df, tf)

            if df.height < self.seq_len + 10:
                continue

            if feature_names is None:
                feature_names = self._feature_cols(df)

            sub_df = df.select(
                feature_names + ["target_direction", "target_return"]
            ).to_pandas()
            sub_df = sub_df.fillna(0.0)

            feats = sub_df[feature_names].values
            y_cls = sub_df["target_direction"].values
            y_reg = sub_df["target_return"].values

            # Include the decision bar, matching inference's latest 60-bar window.
            for i in range(len(feats) - self.seq_len + 1):
                decision = i + self.seq_len - 1
                X_list.append(feats[i : i + self.seq_len])
                y_cls_list.append(y_cls[decision])
                y_reg_list.append(y_reg[decision])
                timestamps.append(str(df[sort_col][decision]))
                label_end_timestamps.append(str(df["target_end_ts"][decision]))

        if not X_list:
            return {"tf": tf, "ok": False, "reason": "insufficient valid rows"}

        X = np.array(X_list, dtype=np.float32)
        y_cls = np.array(y_cls_list, dtype=np.int64)
        y_reg = np.array(y_reg_list, dtype=np.float32)

        out_path = self.output_dir / f"{tf}_sequence.npz"
        np.savez_compressed(
            out_path,
            X=X,
            y_cls=y_cls,
            y_reg=y_reg,
            feature_names=np.array(feature_names),
            timestamps=np.array(timestamps),
            label_end_timestamps=np.array(label_end_timestamps),
        )

        meta = {
            "tf": tf,
            "ok": True,
            "samples": X.shape[0],
            "seq_len": X.shape[1],
            "n_features": X.shape[2],
            "file": str(out_path),
        }
        logger.info(f"Sequence dataset built [{tf}]: {meta}")
        return meta

    def build_all(self) -> dict:
        out = {}
        for tf in ["day", "15minute", "5minute"]:
            out[tf] = self.build_timeframe_sequences(tf)
        return out


sequence_builder = SequenceDatasetBuilder()
