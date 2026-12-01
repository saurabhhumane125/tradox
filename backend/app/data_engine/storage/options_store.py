import json
import sqlite3
from pathlib import Path
from typing import Optional

from app.core.config import get_settings, load_yaml_config
from app.core.logger import setup_logger

logger = setup_logger(__name__)


class OptionsStore:
    """
    Two tables:
      options_snapshots — every fetch (raw metrics per symbol + timestamp)
      options_daily    — end-of-day aggregated metrics (used for features)
    """

    def __init__(self):
        cfg = load_yaml_config("options_config.yaml")
        self.cfg = cfg["options"]
        self.t_snap = cfg["storage"]["db_table_snapshots"]
        self.t_daily = cfg["storage"]["db_table_daily"]
        self.db_path = get_settings().sqlite_db_path
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path)
        conn.executescript(f"""
            CREATE TABLE IF NOT EXISTS {self.t_snap} (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                ts TEXT NOT NULL,
                symbol TEXT NOT NULL,
                kind TEXT NOT NULL,           -- 'index' | 'stock'
                spot REAL,
                atm_strike REAL,
                pcr_oi REAL,
                pcr_vol REAL,
                ce_oi_total REAL,
                pe_oi_total REAL,
                ce_oi_change REAL,
                pe_oi_change REAL,
                max_pain REAL,
                support_strike REAL,
                resistance_strike REAL,
                atm_iv REAL,
                iv_skew REAL,
                notional_cr REAL,
                raw_summary TEXT
            );
            CREATE INDEX IF NOT EXISTS idx_snap_sym_ts ON {self.t_snap}(symbol, ts);

            CREATE TABLE IF NOT EXISTS {self.t_daily} (
                date TEXT NOT NULL,
                symbol TEXT NOT NULL,
                spot REAL,
                pcr_oi REAL,
                pcr_vol REAL,
                pcr_oi_trend_5 REAL,
                ce_oi_change REAL,
                pe_oi_change REAL,
                max_pain REAL,
                spot_vs_maxpain_pct REAL,
                support_strike REAL,
                resistance_strike REAL,
                atm_iv REAL,
                iv_skew REAL,
                signal TEXT,
                PRIMARY KEY (date, symbol)
            );
            CREATE INDEX IF NOT EXISTS idx_daily_sym ON {self.t_daily}(symbol);
        """)
        conn.commit()
        conn.close()

    def _conn(self):
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    def insert_snapshot(self, row: dict) -> None:
        conn = self._conn()
        conn.execute(
            f"""INSERT INTO {self.t_snap}
                (ts, symbol, kind, spot, atm_strike, pcr_oi, pcr_vol,
                 ce_oi_total, pe_oi_total, ce_oi_change, pe_oi_change,
                 max_pain, support_strike, resistance_strike,
                 atm_iv, iv_skew, notional_cr, raw_summary)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                row["ts"],
                row["symbol"],
                row["kind"],
                row.get("spot"),
                row.get("atm_strike"),
                row.get("pcr_oi"),
                row.get("pcr_vol"),
                row.get("ce_oi_total"),
                row.get("pe_oi_total"),
                row.get("ce_oi_change"),
                row.get("pe_oi_change"),
                row.get("max_pain"),
                row.get("support_strike"),
                row.get("resistance_strike"),
                row.get("atm_iv"),
                row.get("iv_skew"),
                row.get("notional_cr"),
                json.dumps(row.get("raw_summary") or {}),
            ),
        )
        conn.commit()
        conn.close()

    def upsert_daily(self, row: dict) -> None:
        conn = self._conn()
        conn.execute(
            f"""INSERT INTO {self.t_daily}
                (date, symbol, spot, pcr_oi, pcr_vol, pcr_oi_trend_5,
                 ce_oi_change, pe_oi_change, max_pain, spot_vs_maxpain_pct,
                 support_strike, resistance_strike, atm_iv, iv_skew, signal)
                VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(date, symbol) DO UPDATE SET
                  spot=excluded.spot, pcr_oi=excluded.pcr_oi,
                  pcr_vol=excluded.pcr_vol, pcr_oi_trend_5=excluded.pcr_oi_trend_5,
                  ce_oi_change=excluded.ce_oi_change, pe_oi_change=excluded.pe_oi_change,
                  max_pain=excluded.max_pain, spot_vs_maxpain_pct=excluded.spot_vs_maxpain_pct,
                  support_strike=excluded.support_strike,
                  resistance_strike=excluded.resistance_strike,
                  atm_iv=excluded.atm_iv, iv_skew=excluded.iv_skew,
                  signal=excluded.signal""",
            (
                row["date"],
                row["symbol"],
                row.get("spot"),
                row.get("pcr_oi"),
                row.get("pcr_vol"),
                row.get("pcr_oi_trend_5"),
                row.get("ce_oi_change"),
                row.get("pe_oi_change"),
                row.get("max_pain"),
                row.get("spot_vs_maxpain_pct"),
                row.get("support_strike"),
                row.get("resistance_strike"),
                row.get("atm_iv"),
                row.get("iv_skew"),
                row.get("signal"),
            ),
        )
        conn.commit()
        conn.close()

    def get_latest_snapshot(self, symbol: str) -> Optional[dict]:
        conn = self._conn()
        row = conn.execute(
            f"SELECT * FROM {self.t_snap} WHERE symbol=? ORDER BY id DESC LIMIT 1",
            (symbol,),
        ).fetchone()
        conn.close()
        return dict(row) if row else None

    def get_daily_history(self, symbol: str, days: int = 400) -> list[dict]:
        conn = self._conn()
        rows = conn.execute(
            f"SELECT * FROM {self.t_daily} WHERE symbol=? ORDER BY date DESC LIMIT ?",
            (symbol, days),
        ).fetchall()
        conn.close()
        return [dict(r) for r in rows]

    def get_all_latest_daily(self) -> list[dict]:
        conn = self._conn()
        rows = conn.execute(
            f"""SELECT d.* FROM {self.t_daily} d
                INNER JOIN (SELECT symbol, MAX(date) AS mx FROM {self.t_daily} GROUP BY symbol) m
                ON d.symbol=m.symbol AND d.date=m.mx"""
        ).fetchall()
        conn.close()
        return [dict(r) for r in rows]


options_store = OptionsStore()
