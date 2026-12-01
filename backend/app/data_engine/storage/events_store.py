import sqlite3
from pathlib import Path

from app.core.config import get_settings, load_yaml_config
from app.core.logger import setup_logger

logger = setup_logger(__name__)


class EventsStore:
    def __init__(self):
        cfg = load_yaml_config("events_config.yaml")
        self.t = cfg["storage"]["events_table"]
        self.db_path = get_settings().sqlite_db_path
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path)
        conn.execute(f"""
            CREATE TABLE IF NOT EXISTS {self.t} (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                event_date TEXT NOT NULL,
                symbol TEXT,
                event_type TEXT NOT NULL,   -- earnings|rbi|budget|fomc|expiry|dividend|split|bonus|other
                title TEXT,
                purpose TEXT,
                sector TEXT,
                source TEXT,
                meta_json TEXT,
                created_at TEXT DEFAULT (datetime('now'))
            );
            """)
        conn.execute(f"CREATE INDEX IF NOT EXISTS idx_evt_date ON {self.t}(event_date)")
        conn.execute(
            f"CREATE INDEX IF NOT EXISTS idx_evt_sym ON {self.t}(symbol, event_date)"
        )
        conn.commit()
        conn.close()

    def _conn(self):
        c = sqlite3.connect(self.db_path)
        c.row_factory = sqlite3.Row
        return c

    def upsert(self, row: dict) -> None:
        """Deduplicate by (event_date, symbol, event_type, title)."""
        conn = self._conn()
        exists = conn.execute(
            f"""SELECT id FROM {self.t}
                WHERE event_date=? AND IFNULL(symbol,'')=IFNULL(?, '')
                AND event_type=? AND IFNULL(title,'')=IFNULL(?, '') LIMIT 1""",
            (
                row.get("event_date"),
                row.get("symbol"),
                row.get("event_type"),
                row.get("title"),
            ),
        ).fetchone()
        if exists:
            conn.close()
            return
        import json as _json

        conn.execute(
            f"""INSERT INTO {self.t}
                (event_date, symbol, event_type, title, purpose, sector, source, meta_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                row.get("event_date"),
                row.get("symbol"),
                row.get("event_type"),
                row.get("title"),
                row.get("purpose"),
                row.get("sector"),
                row.get("source"),
                _json.dumps(row.get("meta") or {}),
            ),
        )
        conn.commit()
        conn.close()

    def get_upcoming(self, days: int = 30) -> list[dict]:
        conn = self._conn()
        rows = conn.execute(
            f"""SELECT * FROM {self.t}
                WHERE date(event_date) BETWEEN date('now') AND date('now', ?)
                ORDER BY event_date ASC""",
            (f"+{days} days",),
        ).fetchall()
        conn.close()
        return [dict(r) for r in rows]

    def get_by_symbol(
        self, symbol: str, from_days: int = -1, to_days: int = 15
    ) -> list[dict]:
        conn = self._conn()
        rows = conn.execute(
            f"""SELECT * FROM {self.t}
                WHERE symbol=? AND date(event_date) BETWEEN date('now', ?) AND date('now', ?)
                ORDER BY event_date ASC""",
            (symbol, f"{from_days} days", f"+{to_days} days"),
        ).fetchall()
        conn.close()
        return [dict(r) for r in rows]

    def get_by_type(self, event_type: str, days: int = 30) -> list[dict]:
        conn = self._conn()
        rows = conn.execute(
            f"""SELECT * FROM {self.t}
                WHERE event_type=? AND date(event_date) BETWEEN date('now') AND date('now', ?)
                ORDER BY event_date ASC""",
            (event_type, f"+{days} days"),
        ).fetchall()
        conn.close()
        return [dict(r) for r in rows]


events_store = EventsStore()
