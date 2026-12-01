import json
from datetime import datetime, timedelta
from typing import Optional

from app.core.config import load_yaml_config
from app.core.logger import setup_logger
from app.monitoring.storage import monitoring_storage

logger = setup_logger(__name__)

try:
    from plyer import notification as _notification

    _PLYER_OK = True
except Exception:
    _PLYER_OK = False


class AlertManager:
    LEVELS = {"info", "warning", "critical"}

    def __init__(self):
        cfg = load_yaml_config("monitoring_config.yaml")["alerts"]
        self.desktop = bool(cfg.get("desktop_notifications", True))
        self.debounce_minutes = int(cfg.get("debounce_minutes", 60))
        self.channels_by_level = {
            "critical": cfg.get("critical_channels", ["desktop", "file", "db"]),
            "warning": cfg.get("warning_channels", ["file", "db"]),
            "info": cfg.get("info_channels", ["file", "db"]),
        }

    def _is_debounced(self, dedupe_key: str) -> bool:
        if not dedupe_key:
            return False
        cutoff = (
            datetime.utcnow() - timedelta(minutes=self.debounce_minutes)
        ).strftime("%Y-%m-%d %H:%M:%S")
        conn = monitoring_storage.get_conn()
        try:
            row = conn.execute(
                "SELECT 1 FROM alerts WHERE dedupe_key=? AND ts>=? LIMIT 1",
                (dedupe_key, cutoff),
            ).fetchone()
            return row is not None
        finally:
            conn.close()

    def _send_desktop(self, title: str, message: str) -> bool:
        if not self.desktop or not _PLYER_OK:
            return False
        try:
            _notification.notify(
                title=f"Tradox — {title}", message=message[:240], timeout=6
            )
            return True
        except Exception as e:
            logger.debug(f"Desktop notify failed: {e}")
            return False

    def emit(
        self,
        level: str,
        category: str,
        title: str,
        message: str = "",
        dedupe_key: Optional[str] = None,
        meta: Optional[dict] = None,
    ) -> bool:
        level = level.lower()
        if level not in self.LEVELS:
            level = "info"

        if self._is_debounced(dedupe_key or ""):
            return False

        channels = self.channels_by_level.get(level, ["file", "db"])
        delivered = []

        if "file" in channels:
            log_fn = {"critical": logger.error, "warning": logger.warning}.get(
                level, logger.info
            )
            log_fn(f"[ALERT:{category}] {title} — {message}")
            delivered.append("file")

        if "desktop" in channels and self._send_desktop(title, message):
            delivered.append("desktop")

        if "db" in channels:
            conn = monitoring_storage.get_conn()
            try:
                conn.execute(
                    """INSERT INTO alerts (level, category, title, message, dedupe_key, delivered_channels, meta_json)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
                    (
                        level,
                        category,
                        title,
                        message,
                        dedupe_key or "",
                        ",".join(delivered) or "db",
                        json.dumps(meta or {}),
                    ),
                )
                conn.commit()
                delivered.append("db")
            finally:
                conn.close()

        return True

    def recent(self, limit: int = 50) -> list[dict]:
        conn = monitoring_storage.get_conn()
        try:
            rows = conn.execute(
                "SELECT * FROM alerts ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()


alert_manager = AlertManager()
