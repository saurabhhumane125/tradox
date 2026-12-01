import sqlite3
from pathlib import Path

from app.core.config import load_yaml_config
from app.core.logger import setup_logger

logger = setup_logger(__name__)


class MonitoringStorage:
    def __init__(self):
        cfg = load_yaml_config("monitoring_config.yaml")
        self.db_path = cfg["storage"]["monitoring_db"]
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init()

    def _init(self):
        conn = sqlite3.connect(self.db_path)
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS health_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT DEFAULT (datetime('now')),
                cpu_pct REAL,
                ram_pct REAL,
                disk_pct REAL,
                gpu_pct REAL,
                api_latency_ms REAL,
                ws_connected INTEGER,
                ws_last_msg_ts TEXT,
                extra_json TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_health_ts ON health_snapshots(ts);

            CREATE TABLE IF NOT EXISTS data_quality_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT DEFAULT (datetime('now')),
                kind TEXT NOT NULL,
                symbol TEXT,
                timeframe TEXT,
                severity TEXT,
                details_json TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_dq_ts ON data_quality_events(ts);
            CREATE INDEX IF NOT EXISTS idx_dq_kind ON data_quality_events(kind);

            CREATE TABLE IF NOT EXISTS alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT DEFAULT (datetime('now')),
                level TEXT NOT NULL,
                category TEXT NOT NULL,
                title TEXT NOT NULL,
                message TEXT,
                dedupe_key TEXT,
                delivered_channels TEXT,
                meta_json TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_alerts_ts ON alerts(ts);
            CREATE INDEX IF NOT EXISTS idx_alerts_dedupe ON alerts(dedupe_key);

            CREATE TABLE IF NOT EXISTS freshness_state (
                key TEXT PRIMARY KEY,
                last_ts TEXT,
                meta_json TEXT,
                updated_at TEXT DEFAULT (datetime('now'))
            );
        """)
        conn.commit()
        conn.close()
        logger.info("Monitoring DB initialized")

    def get_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn


monitoring_storage = MonitoringStorage()
