import json
from datetime import date
from pathlib import Path

from app.core.config import get_settings, load_yaml_config
from app.core.logger import setup_logger

logger = setup_logger(__name__)


class FiiDiiStore:
    """
    Persists parsed FII/DII rows in main SQLite (tradox.db).
    Schema:
      date TEXT PRIMARY KEY,
      fii_cash_buy REAL, fii_cash_sell REAL, fii_cash_net REAL,
      dii_cash_buy REAL, dii_cash_sell REAL, dii_cash_net REAL,
      fii_fno_index_net REAL, fii_fno_stock_net REAL,
      raw_json TEXT
    """

    def __init__(self):
        import sqlite3

        self.cfg = load_yaml_config("fii_dii_config.yaml")["fii_dii"]
        self.table = load_yaml_config("fii_dii_config.yaml")["storage"]["db_table"]
        self.db_path = get_settings().sqlite_db_path
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(self.db_path)
        conn.execute(f"""
            CREATE TABLE IF NOT EXISTS {self.table} (
                date TEXT PRIMARY KEY,
                fii_cash_buy REAL, fii_cash_sell REAL, fii_cash_net REAL,
                dii_cash_buy REAL, dii_cash_sell REAL, dii_cash_net REAL,
                fii_fno_index_net REAL, fii_fno_stock_net REAL,
                raw_json TEXT,
                updated_at TEXT DEFAULT (datetime('now'))
            );
        """)
        conn.commit()
        conn.close()

    def _get_conn(self):
        import sqlite3

        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        return conn

    @staticmethod
    def _parse_cash_rows(rows: list[dict]) -> dict:
        """
        NSE cash payload has category = 'FII/FPI *' and 'DII *'
        Fields: buyValue, sellValue, netValue
        """
        out = {
            "fii_cash_buy": 0.0,
            "fii_cash_sell": 0.0,
            "fii_cash_net": 0.0,
            "dii_cash_buy": 0.0,
            "dii_cash_sell": 0.0,
            "dii_cash_net": 0.0,
        }
        for r in rows or []:
            cat = str(r.get("category", "")).upper()
            try:
                buy = float(r.get("buyValue") or 0)
                sell = float(r.get("sellValue") or 0)
                net = float(r.get("netValue") or (buy - sell))
            except Exception:
                continue
            if "FII" in cat or "FPI" in cat:
                out["fii_cash_buy"] += buy
                out["fii_cash_sell"] += sell
                out["fii_cash_net"] += net
            elif "DII" in cat:
                out["dii_cash_buy"] += buy
                out["dii_cash_sell"] += sell
                out["dii_cash_net"] += net
        return out

    @staticmethod
    def _parse_fno_rows(rows: list[dict]) -> dict:
        out = {"fii_fno_index_net": 0.0, "fii_fno_stock_net": 0.0}
        for r in rows or []:
            name = str(r.get("instrument", "")).upper()
            try:
                net = float(r.get("netValue") or 0)
            except Exception:
                continue
            if "INDEX" in name:
                out["fii_fno_index_net"] += net
            elif "STOCK" in name:
                out["fii_fno_stock_net"] += net
        return out

    def upsert_today(
        self, cash_rows: list[dict] | None, fno_rows: list[dict] | None
    ) -> dict | None:
        if cash_rows is None and fno_rows is None:
            return None
        today = date.today().isoformat()
        parsed = {"date": today}
        parsed.update(self._parse_cash_rows(cash_rows or []))
        parsed.update(self._parse_fno_rows(fno_rows or []))
        parsed["raw_json"] = json.dumps({"cash": cash_rows, "fno": fno_rows})

        conn = self._get_conn()
        conn.execute(
            f"""INSERT INTO {self.table}
                (date, fii_cash_buy, fii_cash_sell, fii_cash_net,
                 dii_cash_buy, dii_cash_sell, dii_cash_net,
                 fii_fno_index_net, fii_fno_stock_net, raw_json)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(date) DO UPDATE SET
                  fii_cash_buy=excluded.fii_cash_buy,
                  fii_cash_sell=excluded.fii_cash_sell,
                  fii_cash_net=excluded.fii_cash_net,
                  dii_cash_buy=excluded.dii_cash_buy,
                  dii_cash_sell=excluded.dii_cash_sell,
                  dii_cash_net=excluded.dii_cash_net,
                  fii_fno_index_net=excluded.fii_fno_index_net,
                  fii_fno_stock_net=excluded.fii_fno_stock_net,
                  raw_json=excluded.raw_json,
                  updated_at=datetime('now')""",
            (
                today,
                parsed["fii_cash_buy"],
                parsed["fii_cash_sell"],
                parsed["fii_cash_net"],
                parsed["dii_cash_buy"],
                parsed["dii_cash_sell"],
                parsed["dii_cash_net"],
                parsed["fii_fno_index_net"],
                parsed["fii_fno_stock_net"],
                parsed["raw_json"],
            ),
        )
        conn.commit()
        conn.close()
        logger.info(
            f"FII/DII upserted for {today}: FII_net={parsed['fii_cash_net']:.0f} DII_net={parsed['dii_cash_net']:.0f}"
        )
        return parsed

    def get_history(self, days: int = 400) -> list[dict]:
        conn = self._get_conn()
        rows = conn.execute(
            f"""SELECT date, fii_cash_buy, fii_cash_sell, fii_cash_net,
                       dii_cash_buy, dii_cash_sell, dii_cash_net,
                       fii_fno_index_net, fii_fno_stock_net
                FROM {self.table} ORDER BY date DESC LIMIT ?""",
            (days,),
        ).fetchall()
        conn.close()
        return [dict(r) for r in rows]

    def get_latest(self) -> dict | None:
        conn = self._get_conn()
        row = conn.execute(
            f"SELECT * FROM {self.table} ORDER BY date DESC LIMIT 1"
        ).fetchone()
        conn.close()
        return dict(row) if row else None


fii_dii_store = FiiDiiStore()
