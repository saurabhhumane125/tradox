import sqlite3
from pathlib import Path

from app.core.logger import setup_logger
from app.paper_engine.config import get_paper_config

logger = setup_logger(__name__)


class PaperStorage:
    def __init__(self):
        self.cfg = get_paper_config()
        self.db_path = self.cfg.db_path()
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init()

    def _init(self):
        conn = sqlite3.connect(self.db_path)
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS portfolios (
                portfolio TEXT PRIMARY KEY,
                cash REAL NOT NULL,
                realized_pnl REAL DEFAULT 0,
                created_at TEXT DEFAULT (datetime('now')),
                updated_at TEXT DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS orders (
                order_id TEXT PRIMARY KEY,
                portfolio TEXT NOT NULL,
                symbol TEXT NOT NULL,
                side TEXT NOT NULL,
                order_type TEXT NOT NULL,
                quantity INTEGER NOT NULL,
                requested_price REAL,
                executed_price REAL,
                executed_qty INTEGER DEFAULT 0,
                stop_loss REAL,
                target_price REAL,
                status TEXT NOT NULL,
                fees REAL DEFAULT 0,
                created_at TEXT,
                executed_at TEXT,
                reject_reason TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_orders_portfolio
                ON orders(portfolio, status);

            CREATE TABLE IF NOT EXISTS positions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                portfolio TEXT NOT NULL,
                symbol TEXT NOT NULL,
                qty INTEGER NOT NULL,
                avg_price REAL NOT NULL,
                stop_loss REAL,
                target_price REAL,
                entry_time TEXT NOT NULL,
                UNIQUE(portfolio, symbol)
            );

            CREATE TABLE IF NOT EXISTS trades (
                trade_id TEXT PRIMARY KEY,
                portfolio TEXT NOT NULL,
                symbol TEXT NOT NULL,
                side TEXT NOT NULL,
                qty INTEGER NOT NULL,
                entry_price REAL NOT NULL,
                exit_price REAL NOT NULL,
                entry_time TEXT NOT NULL,
                exit_time TEXT NOT NULL,
                gross_pnl REAL,
                net_pnl REAL,
                fees REAL,
                reason TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_trades_portfolio
                ON trades(portfolio, exit_time);

            CREATE TABLE IF NOT EXISTS daily_pnl (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                portfolio TEXT NOT NULL,
                date TEXT NOT NULL,
                realized_pnl REAL DEFAULT 0,
                trades_count INTEGER DEFAULT 0,
                UNIQUE(portfolio, date)
            );
        """)
        conn.commit()
        conn.close()
        logger.info("Paper trades DB initialized")

    def get_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn


paper_storage = PaperStorage()
