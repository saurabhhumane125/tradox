import sqlite3
from pathlib import Path

from app.agent.config import get_agent_config
from app.core.logger import setup_logger

logger = setup_logger(__name__)


class AgentStorage:
    def __init__(self):
        self.cfg = get_agent_config()
        self.db_path = self.cfg.db_path()
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init()

    def _init(self):
        conn = sqlite3.connect(self.db_path)
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS decisions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT DEFAULT (datetime('now')),
                symbol TEXT,
                timeframe TEXT,
                action TEXT,
                strategy TEXT,
                score REAL,
                confidence REAL,
                reason TEXT,
                context_json TEXT,
                executed INTEGER DEFAULT 0,
                order_id TEXT
            );

            CREATE INDEX IF NOT EXISTS idx_decisions_symbol
                ON decisions(symbol, created_at);

            CREATE TABLE IF NOT EXISTS suggestions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT DEFAULT (datetime('now')),
                symbol TEXT,
                timeframe TEXT,
                side TEXT,
                score REAL,
                confidence REAL,
                stop_loss REAL,
                target_price REAL,
                quantity INTEGER,
                reason TEXT,
                status TEXT DEFAULT 'PENDING',
                resolved_at TEXT
            );

            CREATE TABLE IF NOT EXISTS agent_state (
                key TEXT PRIMARY KEY,
                value TEXT,
                updated_at TEXT DEFAULT (datetime('now'))
            );

            CREATE TABLE IF NOT EXISTS symbol_cooldowns (
                symbol TEXT PRIMARY KEY,
                until_ts TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS loss_streak (
                id INTEGER PRIMARY KEY CHECK (id = 1),
                consecutive_losses INTEGER DEFAULT 0,
                last_loss_at TEXT,
                cooldown_until TEXT
            );

            INSERT OR IGNORE INTO loss_streak (id, consecutive_losses)
            VALUES (1, 0);
        """)
        conn.commit()
        conn.close()
        logger.info("Agent DB initialized")

    def get_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def get_state(self, key: str, default: str = "") -> str:
        conn = self.get_conn()
        row = conn.execute(
            "SELECT value FROM agent_state WHERE key=?", (key,)
        ).fetchone()
        conn.close()
        return row["value"] if row else default

    def set_state(self, key: str, value: str):
        conn = self.get_conn()
        conn.execute(
            """INSERT INTO agent_state (key, value, updated_at)
               VALUES (?,?,datetime('now'))
               ON CONFLICT(key) DO UPDATE SET
               value=excluded.value, updated_at=datetime('now')""",
            (key, value),
        )
        conn.commit()
        conn.close()


agent_storage = AgentStorage()
