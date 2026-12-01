from app.backtest_engine.models import Portfolio


class BacktestMetrics:
    def summary(self, portfolio: Portfolio) -> dict:
        trades = portfolio.trades
        if not trades:
            return {
                "trades": 0,
                "net_pnl": 0.0,
                "win_rate": 0.0,
                "profit_factor": 0.0,
                "avg_trade": 0.0,
            }

        pnls = [t.net_pnl for t in trades]
        wins = [x for x in pnls if x > 0]
        losses = [x for x in pnls if x < 0]

        profit_factor = (
            (sum(wins) / abs(sum(losses))) if losses and sum(losses) != 0 else 0.0
        )

        return {
            "trades": len(trades),
            "net_pnl": round(sum(pnls), 2),
            "win_rate": round(len(wins) / len(trades), 4),
            "profit_factor": round(profit_factor, 4),
            "avg_trade": round(sum(pnls) / len(trades), 2),
        }
