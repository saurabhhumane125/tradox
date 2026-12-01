import sqlite3
from pathlib import Path

from app.core.config import get_settings, load_yaml_config
from app.core.logger import setup_logger

logger = setup_logger(__name__)


class SectorStore:
    def __init__(self):
        cfg = load_yaml_config("events_config.yaml")
        self.t = cfg["storage"]["sector_table"]
        self.db_path = get_settings().sqlite_db_path
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path)
        conn.execute(f"""
            CREATE TABLE IF NOT EXISTS {self.t} (
                date TEXT NOT NULL,
                sector TEXT NOT NULL,
                index_name TEXT,
                last_price REAL,
                pct_change_1d REAL,
                pct_change_5d REAL,
                pct_change_20d REAL,
                rank_score REAL,
                PRIMARY KEY (date, sector)
            );
        """)
        conn.commit()
        conn.close()

    def _conn(self):
        c = sqlite3.connect(self.db_path)
        c.row_factory = sqlite3.Row
        return c

    def upsert(self, row: dict):
        conn = self._conn()
        conn.execute(
            f"""INSERT INTO {self.t}
                (date, sector, index_name, last_price, pct_change_1d, pct_change_5d, pct_change_20d, rank_score)
                VALUES (?,?,?,?,?,?,?,?)
                ON CONFLICT(date, sector) DO UPDATE SET
                  index_name=excluded.index_name,
                  last_price=excluded.last_price,
                  pct_change_1d=excluded.pct_change_1d,
                  pct_change_5d=excluded.pct_change_5d,
                  pct_change_20d=excluded.pct_change_20d,
                  rank_score=excluded.rank_score""",
            (
                row["date"],
                row["sector"],
                row.get("index_name"),
                row.get("last_price"),
                row.get("pct_change_1d"),
                row.get("pct_change_5d"),
                row.get("pct_change_20d"),
                row.get("rank_score"),
            ),
        )
        conn.commit()
        conn.close()

    def get_latest(self) -> list[dict]:
        conn = self._conn()
        rows = conn.execute(
            f"""SELECT * FROM {self.t}
                WHERE date=(SELECT MAX(date) FROM {self.t})
                ORDER BY rank_score DESC"""
        ).fetchall()
        conn.close()
        return [dict(r) for r in rows]

    def get_history(self, sector: str, days: int = 60) -> list[dict]:
        conn = self._conn()
        rows = conn.execute(
            f"SELECT * FROM {self.t} WHERE sector=? ORDER BY date DESC LIMIT ?",
            (sector, days),
        ).fetchall()
        conn.close()
        return [dict(r) for r in rows]


sector_store = SectorStore()
