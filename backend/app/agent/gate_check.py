from datetime import datetime

from app.core.logger import setup_logger
from app.paper_engine.performance_tracker import performance_tracker
from app.paper_engine.storage import paper_storage

logger = setup_logger(__name__)


class GateCheck:
    """Live gate for real trading — 30 days profitable + Sharpe > 1 + DD < 10%."""

    def evaluate(self) -> dict:
        perf = performance_tracker.summary("agent")

        # Check days active
        conn = paper_storage.get_conn()
        row = conn.execute(
            """SELECT MIN(date) AS first, MAX(date) AS last
               FROM daily_pnl WHERE portfolio='agent'"""
        ).fetchone()
        conn.close()

        days_active = 0
        if row and row["first"] and row["last"]:
            first = datetime.fromisoformat(row["first"])
            last = datetime.fromisoformat(row["last"])
            days_active = (last - first).days + 1

        cond_days = days_active >= 30
        cond_profitable = perf["net_pnl"] > 0
        cond_sharpe = perf["sharpe"] >= 1.0
        cond_dd = perf["max_drawdown_pct"] <= 10.0

        passed = all([cond_days, cond_profitable, cond_sharpe, cond_dd])

        return {
            "passed": passed,
            "conditions": {
                "days_active_ge_30": {
                    "required": 30,
                    "actual": days_active,
                    "pass": cond_days,
                },
                "profitable": {
                    "required": True,
                    "actual": perf["net_pnl"],
                    "pass": cond_profitable,
                },
                "sharpe_ge_1": {
                    "required": 1.0,
                    "actual": perf["sharpe"],
                    "pass": cond_sharpe,
                },
                "max_dd_le_10": {
                    "required": 10.0,
                    "actual": perf["max_drawdown_pct"],
                    "pass": cond_dd,
                },
            },
            "perf": perf,
        }


gate_check = GateCheck()
