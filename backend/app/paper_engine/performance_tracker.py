import math
from datetime import datetime

from app.paper_engine.config import get_paper_config
from app.paper_engine.portfolio import portfolio_manager
from app.paper_engine.storage import paper_storage


class PerformanceTracker:
    def __init__(self):
        self.cfg = get_paper_config()

    def get_trades(self, portfolio: str, limit: int = 500) -> list[dict]:
        conn = paper_storage.get_conn()
        rows = conn.execute(
            "SELECT * FROM trades WHERE portfolio=? ORDER BY exit_time DESC LIMIT ?",
            (portfolio, limit),
        ).fetchall()
        conn.close()
        return [dict(r) for r in rows]

    def get_orders(self, portfolio: str, limit: int = 200) -> list[dict]:
        conn = paper_storage.get_conn()
        rows = conn.execute(
            "SELECT * FROM orders WHERE portfolio=? ORDER BY created_at DESC LIMIT ?",
            (portfolio, limit),
        ).fetchall()
        conn.close()
        return [dict(r) for r in rows]

    def get_daily_pnl(self, portfolio: str, days: int = 30) -> list[dict]:
        conn = paper_storage.get_conn()
        rows = conn.execute(
            """SELECT * FROM daily_pnl WHERE portfolio=?
               ORDER BY date DESC LIMIT ?""",
            (portfolio, days),
        ).fetchall()
        conn.close()
        return [dict(r) for r in rows]

    def summary(self, portfolio: str) -> dict:
        trades = self.get_trades(portfolio, limit=10000)
        pf = portfolio_manager.ensure(portfolio)
        initial = self.cfg.initial_cash(portfolio)

        if not trades:
            return {
                "portfolio": portfolio,
                "total_trades": 0,
                "net_pnl": 0.0,
                "win_rate": 0.0,
                "profit_factor": 0.0,
                "avg_win": 0.0,
                "avg_loss": 0.0,
                "sharpe": 0.0,
                "max_drawdown_pct": 0.0,
                "total_return_pct": 0.0,
                "initial_capital": initial,
            }

        pnls = [float(t["net_pnl"]) for t in trades]
        wins = [x for x in pnls if x > 0]
        losses = [x for x in pnls if x < 0]

        net_pnl = sum(pnls)
        win_rate = len(wins) / len(pnls) if pnls else 0.0
        profit_factor = (
            sum(wins) / abs(sum(losses)) if losses and sum(losses) != 0 else 0.0
        )
        avg_win = sum(wins) / len(wins) if wins else 0.0
        avg_loss = sum(losses) / len(losses) if losses else 0.0

        if len(pnls) > 1:
            mean = sum(pnls) / len(pnls)
            variance = sum((x - mean) ** 2 for x in pnls) / len(pnls)
            std = math.sqrt(variance)
            sharpe = (mean / std) if std > 0 else 0.0
        else:
            sharpe = 0.0

        equity_curve = [initial]
        for p in reversed(pnls):
            equity_curve.append(equity_curve[-1] + p)
        peak = equity_curve[0]
        max_dd = 0.0
        for e in equity_curve:
            if e > peak:
                peak = e
            dd = (peak - e) / peak if peak > 0 else 0.0
            if dd > max_dd:
                max_dd = dd

        total_return = (net_pnl / initial) * 100 if initial > 0 else 0.0

        return {
            "portfolio": portfolio,
            "total_trades": len(pnls),
            "net_pnl": round(net_pnl, 2),
            "win_rate": round(win_rate, 4),
            "profit_factor": round(profit_factor, 4),
            "avg_win": round(avg_win, 2),
            "avg_loss": round(avg_loss, 2),
            "sharpe": round(sharpe, 4),
            "max_drawdown_pct": round(max_dd * 100, 2),
            "total_return_pct": round(total_return, 2),
            "initial_capital": initial,
        }

    def export_csv(self, portfolio: str) -> str:
        import csv

        trades = self.get_trades(portfolio, limit=100000)
        path = (
            self.cfg.export_dir()
            / f"trades_{portfolio}_{datetime.now().strftime('%Y%m%d_%H%M%S')}.csv"
        )

        if not trades:
            path.write_text("no trades")
            return str(path)

        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=trades[0].keys())
            writer.writeheader()
            writer.writerows(trades)

        return str(path)


performance_tracker = PerformanceTracker()
