"""No production DB, model loads, training, or broker requests."""
import ast
from contextlib import closing
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta
import importlib.util
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from zoneinfo import ZoneInfo

import numpy as np
import polars as pl

from app.model_engine.utils.purged_validation import purged_holdout_indices
from app.prediction_engine.forecast_quality import forecast_quality

ROOT = Path(__file__).parents[1]


class PredictionIntegrityTests(unittest.TestCase):
    def test_panel_split_groups_dates_and_purges_overlapping_labels(self):
        dates = np.arange("2026-01-01", "2026-01-21", dtype="datetime64[D]")
        ts = np.tile(dates, 2)  # Deliberately stock-major, not date-major.
        end = ts + np.timedelta64(5, "D")
        train, valid = purged_holdout_indices(ts, end, .25)
        self.assertLess(end[train].max(), ts[valid].min())
        self.assertFalse(set(ts[train]) & set(ts[valid]))
        self.assertEqual(len(valid), 10)
        self.assertEqual(set(train % 20), set(range(10)))

    def test_missing_or_impossible_maturity_fails_closed(self):
        with self.assertRaises(ValueError):
            purged_holdout_indices(["2026-01-01", "2026-01-02"], ["NaT", "2026-01-03"])
        with self.assertRaises(ValueError):
            purged_holdout_indices(["2026-01-02", "2026-01-03"], ["2026-01-01", "2026-01-04"])

    def test_quality_does_not_misrepresent_confidence_or_missing_features(self):
        result = forecast_quality({"close": 100}, {}, ["LightGBM"])
        self.assertFalse(result["live_trading_validated"])
        self.assertEqual(result["status"], "RESEARCH_ONLY")
        self.assertIn("FEATURE_DATE_UNKNOWN", result["reasons"])
        self.assertIn("GRU_UNAVAILABLE", result["reasons"])

    def test_label_timestamp_and_feature_exclusion(self):
        # Load only the class to avoid configured artifact directory creation.
        path = ROOT / "model_engine/utils/targets.py"
        tree = ast.parse(path.read_text())
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef))
        cfg = type("Cfg", (), {"target_profile": lambda _, tf: {"horizon_bars": 2, "direction_threshold": .01},
                                "label_map": lambda _: {"up": 2, "down": 0, "sideways": 1},
                                "sort_column": lambda _: "ts"})()
        ns = {"pl": pl, "get_model_config": lambda: cfg}
        exec(compile(ast.Module(body=[cls], type_ignores=[]), str(path), "exec"), ns)
        frame = pl.DataFrame({"ts": [1, 2, 3, 4], "close": [10., 11., 12., 13.]})
        labeled = ns["TargetBuilder"]().add_targets(frame, "day")
        self.assertEqual(labeled["target_end_ts"].to_list(), [3, 4])

    def test_walk_forward_indices_address_unsorted_input_and_purge_labels(self):
        path = ROOT / "model_engine/utils/time_split.py"
        tree = ast.parse(path.read_text())
        classes = [n for n in tree.body if isinstance(n, ast.ClassDef)]
        from dataclasses import dataclass
        cfg = type("Cfg", (), {"timestamp_column": lambda _: "ts", "n_splits": lambda _: 2,
                                "min_train_rows": lambda _: 1})()
        ns = {"pl": pl, "dataclass": dataclass, "get_model_config": lambda: cfg}
        exec(compile(ast.Module(body=classes, type_ignores=[]), str(path), "exec"), ns)
        frame = pl.DataFrame({"ts": [9, 1, 8, 2, 7, 3, 6, 4, 5],
                              "target_end_ts": [11, 3, 10, 4, 9, 5, 8, 6, 7]})
        splits = ns["WalkForwardSplitter"]().generate(frame)
        self.assertEqual(len(splits), 2)
        for split in splits:
            train, valid = frame[split.train_idx], frame[split.valid_idx]
            self.assertLess(train["target_end_ts"].max(), valid["ts"].min())

    def test_sequence_labels_match_last_input_bar_and_store_maturity(self):
        path = ROOT / "model_engine/training/sequence_dataset.py"
        tree = ast.parse(path.read_text())
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef))
        cls.body = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == "build_timeframe_sequences"]
        ns = {"np": np, "pl": pl}
        from unittest.mock import Mock
        ns["logger"] = Mock()
        exec(compile(ast.Module(body=[cls], type_ignores=[]), str(path), "exec"), ns)
        obj = ns["SequenceDatasetBuilder"]()
        with tempfile.TemporaryDirectory() as tmp:
            obj.feature_dir = obj.output_dir = Path(tmp)
            obj.seq_len = 3
            obj._feature_cols = lambda _: ["close"]
            obj.target_builder = type("Targets", (), {"add_targets": lambda _, df, tf: df})()
            pl.DataFrame({"ts": list(range(20)), "close": list(range(20)),
                          "target_end_ts": list(range(2, 22)), "target_direction": [2] * 20,
                          "target_return": list(range(20))}).write_parquet(Path(tmp) / "TEST_day_features.parquet")
            obj.build_timeframe_sequences("day")
            with np.load(Path(tmp) / "day_sequence.npz") as data:
                self.assertEqual(data["X"][0, -1, 0], data["y_reg"][0])
                self.assertEqual(data["timestamps"][0], "2")
                self.assertEqual(data["label_end_timestamps"][0], "4")
                self.assertEqual(len(data["X"]), 18)

    def test_forecast_is_immutable_even_after_resolution_and_concurrent_logging(self):
        path = ROOT / "prediction_engine/prediction_auditor.py"
        tree = ast.parse(path.read_text())
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef))
        cls.body = [n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name in ("_init_db", "log_forecast")]
        ns = {"sqlite3": sqlite3, "json": json, "date": date, "datetime": datetime,
              "timedelta": timedelta, "ZoneInfo": ZoneInfo}
        exec(compile(ast.Module(body=[cls], type_ignores=[]), str(path), "exec"), ns)
        service = ns["PredictionAuditor"]()
        with tempfile.TemporaryDirectory() as tmp:
            service.db_path = Path(tmp) / "audit.db"
            service._init_db()
            def log(price):
                return service.log_forecast("TEST", 100, 3, "UP", price, 70)
            first = log(105)
            with closing(sqlite3.connect(service.db_path)) as conn:
                conn.execute("UPDATE swing_audits SET status='RESOLVED', actual_price=106, directional_correct=1")
                conn.commit()
                before = conn.execute("SELECT * FROM swing_audits").fetchall()
            with ThreadPoolExecutor(max_workers=4) as executor:
                ids = list(executor.map(log, [110, 120, 130, 140]))
            self.assertEqual(ids, [first] * 4)
            with closing(sqlite3.connect(service.db_path)) as conn:
                self.assertEqual(before, conn.execute("SELECT * FROM swing_audits").fetchall())

    def test_promotion_uses_same_holdout_not_old_registry_score(self):
        path = ROOT / "mlops/model_deployer.py"
        tree = ast.parse(path.read_text())
        cls = next(n for n in tree.body if isinstance(n, ast.ClassDef))
        fn = next(n for n in cls.body if isinstance(n, ast.FunctionDef) and n.name == "_is_better")
        ns = {}
        exec(compile(ast.Module(body=[fn], type_ignores=[]), str(path), "exec"), ns)
        obj = type("Gate", (), {"require_improvement": True, "min_improvement_pct": 1})()
        candidate = {"reg_metrics": {"directional_accuracy": .60}, "validation": {"incumbent_directional_accuracy": .65}}
        self.assertFalse(ns["_is_better"](obj, candidate, {"reg_metrics": {"directional_accuracy": .30}})[0])
        candidate["validation"] = {}
        self.assertFalse(ns["_is_better"](obj, candidate, {"reg_metrics": {"directional_accuracy": .30}})[0])


if __name__ == "__main__":
    unittest.main()
