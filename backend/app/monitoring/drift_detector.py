import json
from pathlib import Path

import numpy as np
import pandas as pd
from scipy import stats

from app.core.config import get_settings, load_yaml_config
from app.core.logger import setup_logger
from app.monitoring.alert_manager import alert_manager
from app.monitoring.storage import monitoring_storage

logger = setup_logger(__name__)


def _psi(expected: np.ndarray, actual: np.ndarray, bins: int = 10) -> float:
    """Population Stability Index."""
    try:
        e = expected[~np.isnan(expected)]
        a = actual[~np.isnan(actual)]
        if len(e) < 20 or len(a) < 20:
            return 0.0
        edges = np.quantile(e, np.linspace(0, 1, bins + 1))
        edges = np.unique(edges)
        if len(edges) < 3:
            return 0.0
        e_hist, _ = np.histogram(e, bins=edges)
        a_hist, _ = np.histogram(a, bins=edges)
        e_pct = np.where(e_hist == 0, 1e-6, e_hist / e_hist.sum())
        a_pct = np.where(a_hist == 0, 1e-6, a_hist / a_hist.sum())
        return float(np.sum((a_pct - e_pct) * np.log(a_pct / e_pct)))
    except Exception:
        return 0.0


class DriftDetector:
    """
    Compares recent feature distribution vs reference (training-era) distribution.
    Uses KS test + PSI. Requires 3 consecutive hits (persisted) before alerting.
    """

    def __init__(self):
        cfg = load_yaml_config("monitoring_config.yaml")["drift"]
        self.ks_p = float(cfg["ks_pvalue_threshold"])
        self.psi_th = float(cfg["psi_threshold"])
        self.min_samples = int(cfg["min_samples"])
        self.hits_required = int(cfg["consecutive_hits_required"])
        self.top_n = int(cfg["features_top_n"])
        self.features_dir = Path(get_settings().data_processed_path) / "features"
        self.registry_path = Path("D:/tradox/models/registry.json")

    def _load_feature_list(self, tf: str) -> list[str]:
        try:
            reg = json.loads(self.registry_path.read_text())
            fpath = reg["timeframes"][tf]["features_file"]
            feats = json.loads(Path(fpath).read_text())
            if isinstance(feats, dict):
                feats = feats.get("features", [])
            return list(feats)[: self.top_n]
        except Exception as e:
            logger.debug(f"feature list load failed for {tf}: {e}")
            return []

    def _load_symbol_parquet(self, symbol: str, tf: str) -> pd.DataFrame | None:
        p = self.features_dir / f"{symbol}_{tf}_features.parquet"
        if not p.exists():
            return None
        try:
            return pd.read_parquet(p)
        except Exception:
            return None

    def _split_reference_recent(
        self, df: pd.DataFrame
    ) -> tuple[pd.DataFrame, pd.DataFrame]:
        n = len(df)
        if n < self.min_samples * 2:
            return df.iloc[: n // 2], df.iloc[n // 2 :]
        # reference = first 70%, recent = last 15%
        ref_end = int(n * 0.7)
        rec_start = int(n * 0.85)
        return df.iloc[:ref_end], df.iloc[rec_start:]

    def _record_hit(self, tf: str, drifted: bool):
        conn = monitoring_storage.get_conn()
        try:
            key = f"drift_hits:{tf}"
            row = conn.execute(
                "SELECT meta_json FROM freshness_state WHERE key=?", (key,)
            ).fetchone()
            hits = 0
            if row and row["meta_json"]:
                try:
                    hits = int(json.loads(row["meta_json"]).get("hits", 0))
                except Exception:
                    hits = 0
            hits = hits + 1 if drifted else 0
            conn.execute(
                """INSERT INTO freshness_state (key, last_ts, meta_json, updated_at)
                   VALUES (?, datetime('now'), ?, datetime('now'))
                   ON CONFLICT(key) DO UPDATE SET
                       last_ts=datetime('now'),
                       meta_json=excluded.meta_json,
                       updated_at=datetime('now')""",
                (key, json.dumps({"hits": hits})),
            )
            conn.commit()
            return hits
        finally:
            conn.close()

    def check_timeframe(self, tf: str, symbols_limit: int = 10) -> dict:
        feats = self._load_feature_list(tf)
        if not feats:
            return {"timeframe": tf, "checked": False, "reason": "no_feature_list"}

        parquets = sorted(self.features_dir.glob(f"*_{tf}_features.parquet"))[
            :symbols_limit
        ]
        if not parquets:
            return {"timeframe": tf, "checked": False, "reason": "no_parquets"}

        drifted_features: dict[str, dict] = {}
        checked_features = 0

        for p in parquets:
            symbol = p.stem.replace(f"_{tf}_features", "")
            df = self._load_symbol_parquet(symbol, tf)
            if df is None or len(df) < 200:
                continue
            ref, rec = self._split_reference_recent(df)
            for f in feats:
                if f not in df.columns:
                    continue
                ref_vals = pd.to_numeric(ref[f], errors="coerce").dropna().values
                rec_vals = pd.to_numeric(rec[f], errors="coerce").dropna().values
                if len(ref_vals) < 100 or len(rec_vals) < 50:
                    continue
                checked_features += 1
                try:
                    ks_stat, ks_p = stats.ks_2samp(ref_vals, rec_vals)
                except Exception:
                    continue
                psi = _psi(ref_vals, rec_vals)
                if ks_p < self.ks_p or psi >= self.psi_th:
                    d = drifted_features.setdefault(
                        f, {"hits": 0, "psi_max": 0.0, "ks_p_min": 1.0}
                    )
                    d["hits"] += 1
                    d["psi_max"] = max(d["psi_max"], round(psi, 4))
                    d["ks_p_min"] = min(d["ks_p_min"], round(float(ks_p), 6))

        drift_ratio = len(drifted_features) / max(1, len(feats))
        drifted = drift_ratio >= 0.3
        hits_streak = self._record_hit(tf, drifted)

        result = {
            "timeframe": tf,
            "checked": True,
            "features_checked": len(feats),
            "features_drifted": len(drifted_features),
            "drift_ratio": round(drift_ratio, 3),
            "drifted": drifted,
            "consecutive_hits": hits_streak,
            "details": drifted_features,
        }

        if hits_streak >= self.hits_required:
            alert_manager.emit(
                "critical",
                "drift",
                f"Model drift confirmed ({tf})",
                f"{len(drifted_features)}/{len(feats)} features drifted x{hits_streak}",
                dedupe_key=f"drift:{tf}",
                meta={"timeframe": tf, "ratio": drift_ratio, "hits": hits_streak},
            )

        return result

    def check_all(self, symbols_limit: int = 10) -> dict:
        out = {}
        for tf in ["1minute", "5minute", "15minute", "30minute", "day"]:
            out[tf] = self.check_timeframe(tf, symbols_limit=symbols_limit)
        return out


drift_detector = DriftDetector()
