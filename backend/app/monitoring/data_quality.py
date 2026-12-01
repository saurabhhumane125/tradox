import asyncio
import json
from datetime import datetime, timedelta
from pathlib import Path

from app.core.config import get_settings, load_yaml_config
from app.core.logger import setup_logger
from app.monitoring.alert_manager import alert_manager
from app.monitoring.storage import monitoring_storage

logger = setup_logger(__name__)


class DataQualityMonitor:
    def __init__(self):
        cfg = load_yaml_config("monitoring_config.yaml")
        self.interval = int(cfg["monitoring"]["data_quality_interval_seconds"])
        self.th = cfg["thresholds"]
        self.features_dir = Path(get_settings().data_processed_path) / "features"
        self._task = None
        self._running = False

    def _log_event(
        self, kind: str, severity: str, details: dict, symbol: str = "", tf: str = ""
    ):
        conn = monitoring_storage.get_conn()
        try:
            conn.execute(
                """INSERT INTO data_quality_events (kind, symbol, timeframe, severity, details_json)
                   VALUES (?, ?, ?, ?, ?)""",
                (kind, symbol, tf, severity, json.dumps(details)),
            )
            conn.commit()
        finally:
            conn.close()

    def check_feature_freshness(self) -> dict:
        """Check newest parquet mtime per timeframe."""
        result = {}
        if not self.features_dir.exists():
            return result
        now = datetime.utcnow()
        stale_after = timedelta(minutes=self.th["feature_stale_minutes"])
        by_tf: dict[str, datetime] = {}
        for p in self.features_dir.glob("*_features.parquet"):
            # NAME_TF_features.parquet
            parts = p.stem.split("_")
            if len(parts) < 3:
                continue
            tf = parts[-2]
            mtime = datetime.utcfromtimestamp(p.stat().st_mtime)
            if tf not in by_tf or mtime > by_tf[tf]:
                by_tf[tf] = mtime
        for tf, mtime in by_tf.items():
            age = now - mtime
            result[tf] = {
                "last": mtime.isoformat(),
                "age_minutes": round(age.total_seconds() / 60, 1),
            }
            if age > stale_after:
                self._log_event(
                    "feature_stale",
                    "warning",
                    {"tf": tf, "age_minutes": result[tf]["age_minutes"]},
                    tf=tf,
                )
                alert_manager.emit(
                    "warning",
                    "data_quality",
                    "Feature store stale",
                    f"{tf} features {result[tf]['age_minutes']}m old",
                    dedupe_key=f"dq:feat:{tf}",
                )
        return result

    def check_prediction_freshness(self) -> dict:
        pred_db = Path(get_settings().sqlite_db_path).parent / "predictions.db"
        if not pred_db.exists():
            return {}
        import sqlite3

        result = {}
        try:
            conn = sqlite3.connect(str(pred_db))
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                "SELECT timeframe, MAX(created_at) AS last FROM predictions GROUP BY timeframe"
            ).fetchall()
            conn.close()
        except Exception as e:
            logger.debug(f"prediction freshness skipped: {e}")
            return {}
        now = datetime.utcnow()
        stale_after = timedelta(minutes=self.th["prediction_stale_minutes"])
        for r in rows:
            tf = r["timeframe"]
            last_str = r["last"]
            if not last_str:
                continue
            try:
                last_dt = datetime.fromisoformat(last_str.replace("Z", ""))
            except Exception:
                continue
            age = now - last_dt
            result[tf] = {
                "last": last_str,
                "age_minutes": round(age.total_seconds() / 60, 1),
            }
            if age > stale_after:
                self._log_event(
                    "prediction_stale",
                    "warning",
                    {"tf": tf, "age_minutes": result[tf]["age_minutes"]},
                    tf=tf,
                )
                alert_manager.emit(
                    "warning",
                    "data_quality",
                    "Predictions stale",
                    f"{tf} predictions {result[tf]['age_minutes']}m old",
                    dedupe_key=f"dq:pred:{tf}",
                )
        return result

    def check_news_freshness(self) -> dict:
        news_db = Path(get_settings().sqlite_db_path).parent / "news.db"
        if not news_db.exists():
            return {}
        import sqlite3

        try:
            conn = sqlite3.connect(str(news_db))
            row = conn.execute("SELECT MAX(created_at) FROM news_items").fetchone()
            conn.close()
        except Exception:
            return {}
        if not row or not row[0]:
            return {}
        last_str = row[0]
        try:
            last_dt = datetime.fromisoformat(last_str.replace("Z", ""))
        except Exception:
            return {"last": last_str}
        age_min = round((datetime.utcnow() - last_dt).total_seconds() / 60, 1)
        stale = age_min > self.th["news_stale_minutes"]
        if stale:
            alert_manager.emit(
                "warning",
                "data_quality",
                "News feed stale",
                f"Last news {age_min}m ago",
                dedupe_key="dq:news",
            )
        return {"last": last_str, "age_minutes": age_min, "stale": stale}

    def run_all(self) -> dict:
        return {
            "features": self.check_feature_freshness(),
            "predictions": self.check_prediction_freshness(),
            "news": self.check_news_freshness(),
        }

    def recent_events(self, limit: int = 100) -> list[dict]:
        conn = monitoring_storage.get_conn()
        try:
            rows = conn.execute(
                "SELECT * FROM data_quality_events ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    async def loop(self):
        self._running = True
        while self._running:
            try:
                self.run_all()
            except Exception as e:
                logger.error(f"data_quality loop error: {e}")
            await asyncio.sleep(self.interval)

    def start(self):
        if self._task and not self._task.done():
            return
        self._task = asyncio.create_task(self.loop())
        logger.info("DataQualityMonitor loop started")

    def stop(self):
        self._running = False


data_quality_monitor = DataQualityMonitor()
