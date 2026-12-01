import json
from datetime import datetime, timedelta
from typing import Optional

from app.agent.config import get_agent_config
from app.agent.storage import agent_storage
from app.core.logger import setup_logger

logger = setup_logger(__name__)


class DecisionLogger:
    def __init__(self):
        self.cfg = get_agent_config()

    def log(
        self,
        symbol: str,
        timeframe: str,
        action: str,
        strategy: str,
        score: float,
        confidence: float,
        reason: str,
        context: dict,
        executed: bool = False,
        order_id: Optional[str] = None,
    ) -> int:
        if not self.cfg.log_every():
            return -1

        conn = agent_storage.get_conn()
        cur = conn.execute(
            """INSERT INTO decisions
               (symbol, timeframe, action, strategy, score, confidence,
                reason, context_json, executed, order_id)
               VALUES (?,?,?,?,?,?,?,?,?,?)""",
            (
                symbol,
                timeframe,
                action,
                strategy,
                score,
                confidence,
                reason,
                json.dumps(context, default=str),
                int(executed),
                order_id,
            ),
        )
        did = int(cur.lastrowid or 0)

        conn.commit()
        conn.close()

        logger.info(
            f"[AGENT] {action} {symbol} {timeframe} | "
            f"strat={strategy} score={score:.2f} conf={confidence:.2f} | {reason}"
        )
        return did

    def get_recent(self, limit: int = 100) -> list[dict]:
        conn = agent_storage.get_conn()
        rows = conn.execute(
            "SELECT * FROM decisions ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
        conn.close()
        return [dict(r) for r in rows]

    def get_by_symbol(self, symbol: str, limit: int = 50) -> list[dict]:
        conn = agent_storage.get_conn()
        rows = conn.execute(
            """SELECT * FROM decisions WHERE symbol=?
               ORDER BY created_at DESC LIMIT ?""",
            (symbol.upper(), limit),
        ).fetchall()
        conn.close()
        return [dict(r) for r in rows]

    def cleanup_old(self):
        cutoff = (datetime.now() - timedelta(days=self.cfg.keep_days())).isoformat()
        conn = agent_storage.get_conn()
        conn.execute("DELETE FROM decisions WHERE created_at < ?", (cutoff,))
        conn.commit()
        conn.close()


decision_logger = DecisionLogger()
