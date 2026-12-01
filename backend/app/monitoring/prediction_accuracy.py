import sqlite3
from datetime import datetime, timedelta
from pathlib import Path

from app.core.config import get_settings, load_yaml_config
from app.core.logger import setup_logger
from app.monitoring.alert_manager import alert_manager

logger = setup_logger(__name__)


class PredictionAccuracy:
    """
    Reads predictions.db and computes directional accuracy per timeframe
    by joining predicted direction/price vs actual next candle close.
    Actuals come from tradox.db intraday_candles / daily_candles.
    """

    def __init__(self):
        cfg = load_yaml_config("monitoring_config.yaml")["model_monitor"]
        self.min_samples = int(cfg["min_samples_for_accuracy"])
        self.drop_pct = float(cfg["accuracy_drop_pct"])
        self.baselines = cfg["directional_baseline"]
        base = Path(get_settings().sqlite_db_path).parent
        self.pred_db = str(base / "predictions.db")
        self.main_db = get_settings().sqlite_db_path

    def _fetch_predictions(self, tf: str, hours: int = 72) -> list[dict]:
        if not Path(self.pred_db).exists():
            return []
        cutoff = (datetime.utcnow() - timedelta(hours=hours)).strftime(
            "%Y-%m-%d %H:%M:%S"
        )
        try:
            conn = sqlite3.connect(self.pred_db)
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                """SELECT symbol, timeframe, direction, current_price, target_price, created_at
                   FROM predictions
                   WHERE timeframe=? AND created_at>=?""",
                (tf, cutoff),
            ).fetchall()
            conn.close()
            return [dict(r) for r in rows]
        except Exception as e:
            logger.debug(f"fetch_predictions failed: {e}")
            return []

    def _actual_next_close(self, symbol: str, tf: str, ts: str) -> float | None:
        try:
            conn = sqlite3.connect(self.main_db)
            table = "daily_candles" if tf == "day" else "intraday_candles"
            if tf == "day":
                row = conn.execute(
                    f"SELECT close FROM {table} WHERE symbol=? AND datetime>? ORDER BY datetime ASC LIMIT 1",
                    (symbol, ts),
                ).fetchone()
            else:
                row = conn.execute(
                    f"SELECT close FROM {table} WHERE symbol=? AND interval=? AND datetime>? ORDER BY datetime ASC LIMIT 1",
                    (symbol, tf, ts),
                ).fetchone()
            conn.close()
            return float(row[0]) if row else None
        except Exception:
            return None

    def compute(self, tf: str, hours: int = 72) -> dict:
        preds = self._fetch_predictions(tf, hours=hours)
        if len(preds) < self.min_samples:
            return {"timeframe": tf, "samples": len(preds), "sufficient": False}

        correct = 0
        total = 0
        mae_num = 0.0
        mae_cnt = 0
        for p in preds:
            actual = self._actual_next_close(p["symbol"], tf, p["created_at"])
            if actual is None or not p.get("current_price"):
                continue
            cur = float(p["current_price"])
            direction = (p.get("direction") or "").lower()
            actual_dir = (
                "up" if actual > cur else ("down" if actual < cur else "sideways")
            )
            if direction and direction in ("up", "down", "sideways"):
                total += 1
                if direction == actual_dir:
                    correct += 1
            if p.get("target_price"):
                mae_num += abs(float(p["target_price"]) - actual)
                mae_cnt += 1

        if total == 0:
            return {"timeframe": tf, "samples": len(preds), "sufficient": False}

        acc = correct / total
        baseline = float(self.baselines.get(tf, 0.5))
        drop = (baseline - acc) * 100.0
        result = {
            "timeframe": tf,
            "samples": total,
            "directional_accuracy": round(acc, 4),
            "baseline": baseline,
            "drop_pct": round(drop, 2),
            "mae": round(mae_num / mae_cnt, 6) if mae_cnt else None,
            "sufficient": True,
        }
        if drop >= self.drop_pct:
            alert_manager.emit(
                "warning",
                "model",
                f"Accuracy drop ({tf})",
                f"acc={acc:.3f} baseline={baseline:.3f} drop={drop:.1f}%",
                dedupe_key=f"model:acc:{tf}",
                meta=result,
            )
        return result

    def compute_all(self, hours: int = 72) -> dict:
        out = {}
        for tf in self.baselines.keys():
            out[tf] = self.compute(tf, hours=hours)
        return out


prediction_accuracy = PredictionAccuracy()
