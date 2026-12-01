# app/prediction_engine/prediction_store.py

import json
import sqlite3
from pathlib import Path

from app.core.config import load_yaml_config
from app.core.logger import setup_logger

logger = setup_logger(__name__)


class PredictionStore:
    def __init__(self):
        cfg = load_yaml_config("prediction_config.yaml")
        self.db_path = cfg["storage"]["predictions_db"]
        Path(self.db_path).parent.mkdir(parents=True, exist_ok=True)
        self._init()

    def _init(self):
        conn = sqlite3.connect(self.db_path)
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS predictions (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                symbol TEXT NOT NULL,
                timeframe TEXT NOT NULL,
                signal TEXT,
                direction TEXT,
                confidence REAL,
                current_price REAL,
                target_price REAL,
                target_bullish REAL,
                target_bearish REAL,
                stop_loss REAL,
                target1 REAL,
                target2 REAL,
                risk_reward REAL,
                position_size_inr REAL,
                quantity INTEGER,
                news_sentiment REAL,
                risk_level TEXT,
                regime TEXT,
                model_agreement TEXT,
                full_json TEXT,
                created_at TEXT DEFAULT (datetime('now'))
            );
            CREATE INDEX IF NOT EXISTS idx_pred_symbol_tf
                ON predictions(symbol, timeframe);
            CREATE INDEX IF NOT EXISTS idx_pred_created
                ON predictions(created_at);
        """)
        conn.commit()
        conn.close()
        logger.info("Prediction store initialized")

    def save(self, prediction: dict) -> int:
        conn = sqlite3.connect(self.db_path)
        try:
            cur = conn.execute(
                """INSERT INTO predictions
                   (symbol, timeframe, signal, direction, confidence,
                    current_price, target_price, target_bullish,
                    target_bearish, stop_loss, target1, target2,
                    risk_reward, position_size_inr, quantity,
                    news_sentiment, risk_level, regime,
                    model_agreement, full_json)
                   VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                (
                    prediction.get("symbol"),
                    prediction.get("timeframe"),
                    prediction.get("signal"),
                    json.dumps(prediction.get("direction"), default=str),
                    prediction.get("confidence"),
                    prediction.get("current_price"),
                    prediction.get("target_price"),
                    prediction.get("target_bullish"),
                    prediction.get("target_bearish"),
                    prediction.get("stop_loss"),
                    prediction.get("target1"),
                    prediction.get("target2"),
                    prediction.get("risk_reward"),
                    prediction.get("position_size_inr"),
                    prediction.get("quantity"),
                    prediction.get("news_sentiment"),
                    prediction.get("risk_level"),
                    prediction.get("regime"),
                    prediction.get("model_agreement"),
                    json.dumps(prediction, default=str),
                ),
            )
            conn.commit()
            return cur.lastrowid
        except Exception as e:
            logger.error(f"Prediction save error: {e}")
            return -1
        finally:
            conn.close()

    def get_latest(self, symbol: str, timeframe: str) -> dict:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cur = conn.execute(
            """SELECT full_json FROM predictions
               WHERE symbol=? AND timeframe=?
               ORDER BY created_at DESC LIMIT 1""",
            (symbol.upper(), timeframe),
        )
        row = cur.fetchone()
        conn.close()
        if not row:
            return {}
        try:
            return json.loads(row["full_json"])
        except Exception:
            return {}

    def get_history(self, symbol: str, timeframe: str, limit: int = 50) -> list[dict]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cur = conn.execute(
            """SELECT symbol, timeframe, signal, direction,
                      confidence, current_price, target_price,
                      risk_level, regime, created_at
               FROM predictions
               WHERE symbol=? AND timeframe=?
               ORDER BY created_at DESC LIMIT ?""",
            (symbol.upper(), timeframe, limit),
        )
        rows = [dict(r) for r in cur.fetchall()]
        conn.close()
        return rows

    def get_recent_signals(self, limit: int = 100) -> list[dict]:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        cur = conn.execute(
            """SELECT symbol, timeframe, signal, direction,
                      confidence, current_price, target_price,
                      risk_reward, risk_level, created_at
               FROM predictions
               WHERE signal IN ('BUY','SELL')
               ORDER BY created_at DESC LIMIT ?""",
            (limit,),
        )
        rows = [dict(r) for r in cur.fetchall()]
        conn.close()
        return rows


prediction_store = PredictionStore()
