import sqlite3
from pathlib import Path

from app.core.logger import setup_logger
from app.live_engine.config import get_live_config

logger = setup_logger(__name__)


class LiveStorage:
    def __init__(self):
        self.cfg = get_live_config()
        self.db_path = self.cfg.db_path()
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init()

    def _init(self):
        conn = sqlite3.connect(self.db_path)
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS live_orders (
                idempotency_key TEXT PRIMARY KEY,
                broker_order_id TEXT,
                ledger TEXT NOT NULL,
                symbol TEXT NOT NULL,
                side TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                order_type TEXT NOT NULL,
                product TEXT,
                variety TEXT,
                price REAL,
                trigger_price REAL,
                status TEXT NOT NULL,
                filled_qty INTEGER DEFAULT 0,
                avg_fill_price REAL,
                stop_loss REAL,
                target_price REAL,
                dry_run INTEGER DEFAULT 0,
                request_json TEXT,
                response_json TEXT,
                error TEXT,
                created_at TEXT DEFAULT (datetime('now')),
                updated_at TEXT DEFAULT (datetime('now'))
            );

            CREATE INDEX IF NOT EXISTS idx_live_orders_broker_id
                ON live_orders(broker_order_id);
            CREATE INDEX IF NOT EXISTS idx_live_orders_ledger
                ON live_orders(ledger, status);

            CREATE TABLE IF NOT EXISTS live_positions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ledger TEXT NOT NULL,
                symbol TEXT NOT NULL,
                qty INTEGER NOT NULL,
                avg_price REAL NOT NULL,
                stop_loss REAL,
                target_price REAL,
                broker_snapshot TEXT,
                updated_at TEXT DEFAULT (datetime('now')),
                UNIQUE(ledger, symbol)
            );

            CREATE TABLE IF NOT EXISTS reconcile_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                run_at TEXT DEFAULT (datetime('now')),
                kind TEXT NOT NULL,
                diff_json TEXT,
                notes TEXT
            );

            CREATE TABLE IF NOT EXISTS live_state (
                key TEXT PRIMARY KEY,
                value TEXT,
                updated_at TEXT DEFAULT (datetime('now'))
            );
        """)
        conn.commit()
        conn.close()
        logger.info("Live trading DB initialized")

    def get_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn


live_storage = LiveStorage()
