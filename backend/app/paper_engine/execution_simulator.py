from app.paper_engine.config import get_paper_config


class ExecutionSimulator:
    def __init__(self):
        self.cfg = get_paper_config()

    def apply_slippage(self, side: str, price: float) -> float:
        slip = self.cfg.slippage_pct()
        if side.lower() == "buy":
            return round(price * (1 + slip), 2)
        return round(price * (1 - slip), 2)

    def simulate_market_fill(
        self,
        side: str,
        qty: int,
        current_price: float,
        current_volume: int,
    ) -> tuple[float, int]:
        """Returns (executed_price, executed_qty)."""
        exec_price = self.apply_slippage(side, current_price)

        max_qty = int(current_volume * self.cfg.partial_fill_ratio())
        if max_qty <= 0:
            return exec_price, qty

        executed_qty = min(qty, max_qty) if max_qty > 0 else qty
        return exec_price, executed_qty

    def check_limit_touch(
        self,
        side: str,
        limit_price: float,
        candle_high: float,
        candle_low: float,
    ) -> bool:
        if side.lower() == "buy":
            return candle_low <= limit_price
        return candle_high >= limit_price

    def check_sl_touch(
        self,
        side: str,
        sl_price: float,
        candle_high: float,
        candle_low: float,
    ) -> bool:
        if side.lower() == "buy":
            return candle_low <= sl_price
        return candle_high >= sl_price

    def check_target_touch(
        self,
        side: str,
        target_price: float,
        candle_high: float,
        candle_low: float,
    ) -> bool:
        if side.lower() == "buy":
            return candle_high >= target_price
        return candle_low <= target_price


execution_simulator = ExecutionSimulator()
