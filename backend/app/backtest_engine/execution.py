from app.backtest_engine.config import get_backtest_config


class ExecutionModel:
    def __init__(self):
        self.cfg = get_backtest_config()

    def apply_slippage(self, side: str, price: float) -> float:
        slip = self.cfg.slippage_pct()
        if side.lower() == "buy":
            return price * (1 + slip)
        return price * (1 - slip)
