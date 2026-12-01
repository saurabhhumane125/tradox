import sqlite3
from pathlib import Path

from app.core.config import load_yaml_config
from app.core.logger import setup_logger

logger = setup_logger(__name__)


class AssistantStorage:
    def __init__(self):
        cfg = load_yaml_config("assistant_config.yaml")
        self.db_path = cfg["storage"]["chat_db"]
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init()

    def _init(self):
        conn = sqlite3.connect(self.db_path)
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS sessions (
                session_id TEXT PRIMARY KEY,
                created_at TEXT DEFAULT (datetime('now')),
                updated_at TEXT DEFAULT (datetime('now')),
                title TEXT
            );
            CREATE TABLE IF NOT EXISTS messages (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT NOT NULL,
                role TEXT NOT NULL,        -- user | assistant | tool | system
                content TEXT NOT NULL,
                tool_calls_json TEXT,
                tool_name TEXT,
                created_at TEXT DEFAULT (datetime('now')),
                latency_ms INTEGER
            );
            CREATE INDEX IF NOT EXISTS idx_msgs_sess ON messages(session_id, created_at);

            CREATE TABLE IF NOT EXISTS tool_calls (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                session_id TEXT,
                tool_name TEXT NOT NULL,
                args_json TEXT,
                result_json TEXT,
                ok INTEGER,
                error TEXT,
                created_at TEXT DEFAULT (datetime('now'))
            );
        """)
        conn.commit()
        conn.close()
        logger.info("Assistant DB initialized")

    def get_conn(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn


assistant_storage = AssistantStorage()
