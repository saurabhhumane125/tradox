# app/prediction_engine/profit_filter.py

from app.core.config import load_yaml_config
from app.core.logger import setup_logger

logger = setup_logger(__name__)


class ProfitFilter:
    def __init__(self):
        cfg = load_yaml_config("prediction_config.yaml")
        self.min_move = float(cfg["signal"]["min_expected_move_pct"])
        self.cost_buffer = float(cfg["signal"]["cost_buffer_pct"])

        bt_cfg = load_yaml_config("backtest_config.yaml")
        costs = bt_cfg["costs"]
        exec_cfg = bt_cfg["execution"]

        self.slippage = float(exec_cfg["slippage_pct"])
        self.brokerage = float(exec_cfg["brokerage_per_order"])
        self.stt = float(costs["stt_pct_sell"])
        self.exchange = float(costs["exchange_txn_pct"])
        self.stamp = float(costs["stamp_duty_pct_buy"])
        self.gst = float(costs["gst_pct"])

    def estimate_total_cost_pct(self, price: float, qty: int) -> float:
        if price <= 0 or qty <= 0:
            return self.cost_buffer
        turnover = price * qty
        brok = self.brokerage * 2
        stt = turnover * self.stt
        exc = turnover * self.exchange * 2
        stamp = turnover * self.stamp
        gst = brok * self.gst
        slip = turnover * self.slippage * 2
        total = brok + stt + exc + stamp + gst + slip
        return total / turnover

    def passes(
        self,
        predicted_return: float,
        price: float,
        qty: int,
    ) -> tuple[bool, float]:
        cost_pct = self.estimate_total_cost_pct(price, qty)
        net_move = abs(predicted_return) - cost_pct
        passes = net_move >= self.min_move
        return passes, round(net_move, 6)


profit_filter = ProfitFilter()
