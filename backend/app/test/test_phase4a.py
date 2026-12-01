from app.backtest_engine.metrics import BacktestMetrics
from app.backtest_engine.portfolio_manager import PortfolioManager

pm = PortfolioManager()
pf = pm.create()

pm.open_long(
    pf, "RELIANCE", 1000, "2026-08-02 10:00:00", stop_loss=980, target_price=1040
)
pm.update_mark(pf, "RELIANCE", 1030)
pm.close_position(pf, "RELIANCE", 1030, "2026-08-02 11:00:00", "target_test")

print({"cash": pf.cash, "positions": len(pf.positions), "trades": len(pf.trades)})
print(BacktestMetrics().summary(pf))
