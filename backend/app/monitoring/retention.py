from datetime import datetime, timedelta
from pathlib import Path

from app.core.config import get_settings, load_yaml_config
from app.core.logger import setup_logger
from app.monitoring.storage import monitoring_storage

logger = setup_logger(__name__)


class RetentionManager:
    def __init__(self):
        cfg = load_yaml_config("monitoring_config.yaml")["retention"]
        self.logs_days = int(cfg["logs_days"])
        self.pred_days = int(cfg["predictions_days"])
        self.health_days = int(cfg["health_snapshots_days"])
        self.alerts_days = int(cfg["alerts_days"])

    def cleanup_logs(self) -> int:
        log_dir = Path(get_settings().log_dir)
        if not log_dir.exists():
            return 0
        cutoff = datetime.now() - timedelta(days=self.logs_days)
        removed = 0
        for p in log_dir.glob("tradox_*.log"):
            try:
                if datetime.fromtimestamp(p.stat().st_mtime) < cutoff:
                    p.unlink()
                    removed += 1
            except Exception:
                pass
        return removed

    def cleanup_monitoring_tables(self) -> dict:
        conn = monitoring_storage.get_conn()
        try:
            cur = conn.execute(
                "DELETE FROM health_snapshots WHERE ts < datetime('now', ?)",
                (f"-{self.health_days} days",),
            )
            h = cur.rowcount
            cur = conn.execute(
                "DELETE FROM alerts WHERE ts < datetime('now', ?)",
                (f"-{self.alerts_days} days",),
            )
            a = cur.rowcount
            conn.commit()
            return {"health_deleted": h, "alerts_deleted": a}
        finally:
            conn.close()

    def cleanup_predictions(self) -> int:
        pred_db = Path(get_settings().sqlite_db_path).parent / "predictions.db"
        if not pred_db.exists():
            return 0
        import sqlite3

        try:
            conn = sqlite3.connect(str(pred_db))
            cur = conn.execute(
                "DELETE FROM predictions WHERE created_at < datetime('now', ?)",
                (f"-{self.pred_days} days",),
            )
            n = cur.rowcount
            conn.commit()
            conn.close()
            return n
        except Exception as e:
            logger.debug(f"cleanup_predictions skipped: {e}")
            return 0

    def run_all(self) -> dict:
        return {
            "logs_removed": self.cleanup_logs(),
            "monitoring": self.cleanup_monitoring_tables(),
            "predictions_removed": self.cleanup_predictions(),
        }


retention_manager = RetentionManager()
