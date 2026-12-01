# backend/app/mlops/lgbm_retrainer.py

import json
import time
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import joblib
import numpy as np
import polars as pl
from lightgbm import LGBMClassifier, LGBMRegressor
from sklearn.metrics import (
    accuracy_score,
    f1_score,
    mean_absolute_error,
    mean_squared_error,
)

from app.core.logger import setup_logger
from app.mlops.experiment_tracker import experiment_tracker
from app.model_engine.utils.dataset_builder import DatasetBuilder
from app.model_engine.utils.model_config import get_model_config
from app.model_engine.utils.purged_validation import purged_holdout_indices
from app.model_engine.registry.model_registry import model_registry

logger = setup_logger(__name__)


class LGBMRetrainer:
    """
    Local LightGBM retrain per timeframe.
    Universal model training with a purged chronological holdout.
    Saves candidate models to models/candidates/ (deployer promotes them).
    """

    def __init__(self):
        self.cfg = get_model_config()
        self.builder = DatasetBuilder()
        self.candidates_dir = Path("D:/tradox/models/candidates")
        self.candidates_dir.mkdir(parents=True, exist_ok=True)

    def _rebuild_dataset(self, tf: str) -> pl.DataFrame:
        df, meta = self.builder.build_timeframe_dataset(tf, save=True)
        logger.info(f"[retrain:{tf}] dataset rebuilt: {meta}")
        return df

    def _feature_cols(self, df: pl.DataFrame) -> list[str]:
        drop = set(self.cfg.feature_drop())
        return [c for c in df.columns if c not in drop]

    def _time_split(
        self, df: pl.DataFrame, val_frac: float = 0.15
    ) -> tuple[pl.DataFrame, pl.DataFrame]:
        train_idx, val_idx = purged_holdout_indices(
            df[self.cfg.timestamp_column()].to_list(),
            df["target_end_ts"].to_list(), val_frac,
        )
        return df[train_idx.tolist()], df[val_idx.tolist()]

    def _train_one(self, tf: str) -> dict[str, Any]:
        t0 = time.time()
        df = self._rebuild_dataset(tf)
        if df.is_empty():
            return {"timeframe": tf, "ok": False, "reason": "empty_dataset"}

        if "target_direction" not in df.columns or "target_return" not in df.columns:
            return {"timeframe": tf, "ok": False, "reason": "missing_targets"}

        train, val = self._time_split(df, val_frac=0.15)
        feats = self._feature_cols(df)
        # keep only numeric feature cols
        numeric = [
            c
            for c in feats
            if train[c].dtype not in (pl.Utf8, pl.Categorical, pl.Boolean)
        ]
        X_train = train.select(numeric).to_pandas()
        X_val = val.select(numeric).to_pandas()

        y_train_cls = train["target_direction"].to_pandas()
        y_val_cls = val["target_direction"].to_pandas()
        y_train_reg = train["target_return"].to_pandas()
        y_val_reg = val["target_return"].to_pandas()

        cls_params = self.cfg.raw()["lightgbm"]["classifier"]
        reg_params = self.cfg.raw()["lightgbm"]["regressor"]

        clf = LGBMClassifier(**cls_params)
        clf.fit(X_train, y_train_cls)

        y_pred_cls = np.asarray(clf.predict(X_val))
        y_val_cls_arr = np.asarray(y_val_cls)

        clf_metrics = {
            "accuracy": float(accuracy_score(y_val_cls_arr, y_pred_cls)),
            "f1_macro": float(f1_score(y_val_cls_arr, y_pred_cls, average="macro")),
        }

        reg = LGBMRegressor(**reg_params)
        reg.fit(X_train, y_train_reg)

        y_pred_reg = np.asarray(reg.predict(X_val), dtype=np.float64)
        y_val_reg_arr = np.asarray(y_val_reg, dtype=np.float64)

        rmse = float(np.sqrt(mean_squared_error(y_val_reg_arr, y_pred_reg)))
        dir_acc = float(np.mean(np.sign(y_pred_reg) == np.sign(y_val_reg_arr)))
        reg_metrics = {
            "mae": float(mean_absolute_error(y_val_reg_arr, y_pred_reg)),
            "rmse": rmse,
            "directional_accuracy": dir_acc,
        }
        majority = int(train["target_direction"].mode()[0])
        validation = {
            "method": "purged_chronological_holdout_v1",
            "train_rows": train.height, "validation_rows": val.height,
            "train_label_end": str(train["target_end_ts"].max()),
            "validation_start": str(val[self.cfg.timestamp_column()].min()),
            "validation_end": str(val[self.cfg.timestamp_column()].max()),
            "majority_accuracy": float(np.mean(y_val_cls_arr == majority)),
            "zero_return_mae": float(np.mean(np.abs(y_val_reg_arr))),
            "beats_baselines": bool(
                clf_metrics["accuracy"] > float(np.mean(y_val_cls_arr == majority))
                and reg_metrics["mae"] < float(np.mean(np.abs(y_val_reg_arr)))
            ),
        }
        # Historical registry scores come from different periods; compare the
        # incumbent on this exact holdout instead of comparing unrelated scores.
        incumbent = model_registry.get_timeframe_entry(tf)
        if incumbent:
            try:
                incumbent_features = json.loads(Path(incumbent["features_file"]).read_text())["features"]
                incumbent_reg = joblib.load(incumbent["regressor"])
                incumbent_returns = np.asarray(incumbent_reg.predict(val.select(incumbent_features).to_pandas()))
                validation["incumbent_directional_accuracy"] = float(
                    np.mean(np.sign(incumbent_returns) == np.sign(y_val_reg_arr))
                )
            except Exception:
                validation["incumbent_comparison_unavailable"] = True

        version = datetime.utcnow().strftime("%Y%m%d_%H%M%S")
        clf_path = self.candidates_dir / f"{tf}_classifier_{version}.pkl"
        reg_path = self.candidates_dir / f"{tf}_regressor_{version}.pkl"
        feats_path = self.candidates_dir / f"{tf}_features_{version}.json"
        joblib.dump(clf, clf_path)
        joblib.dump(reg, reg_path)
        feats_path.write_text(json.dumps({"features": numeric}))
        report_path = self.candidates_dir / f"{tf}_validation_{version}.json"
        report_path.write_text(json.dumps({
            "timeframe": tf, "version": version, "validation": validation,
            "clf_metrics": clf_metrics, "reg_metrics": reg_metrics,
            "limitations": ["single_holdout_not_walk_forward", "not_proof_of_live_profitability"],
        }, indent=2))

        run_id = experiment_tracker.log_run(
            tf,
            params={**cls_params, "rows": df.height, "n_features": len(numeric)},
            metrics={
                **{f"clf_{k}": v for k, v in clf_metrics.items()},
                **{f"reg_{k}": v for k, v in reg_metrics.items()},
                "train_seconds": time.time() - t0,
            },
            artifact_paths=[str(clf_path), str(reg_path), str(feats_path), str(report_path)],
        )

        return {
            "timeframe": tf,
            "ok": True,
            "version": version,
            "rows_trained_on": df.height,
            "n_features": len(numeric),
            "clf_metrics": clf_metrics,
            "reg_metrics": reg_metrics,
            "validation": validation,
            "candidate": {
                "classifier": str(clf_path),
                "regressor": str(reg_path),
                "features_file": str(feats_path),
            },
            "mlflow_run_id": run_id,
            "train_seconds": round(time.time() - t0, 2),
        }

    def retrain(self, timeframes: Optional[list[str]] = None) -> dict[str, Any]:
        tfs = timeframes or self.cfg.allowed_timeframes()
        out = {}
        for tf in tfs:
            try:
                out[tf] = self._train_one(tf)
            except Exception as e:
                logger.error(f"retrain {tf} failed: {e}")
                out[tf] = {"timeframe": tf, "ok": False, "reason": str(e)}
        return out


lgbm_retrainer = LGBMRetrainer()
