from app.backtest_engine.config import get_backtest_config


class CostModel:
    def __init__(self):
        self.cfg = get_backtest_config()

    def _brokerage(self) -> float:
        return self.cfg.brokerage_per_order()

    def calculate(self, side: str, turnover: float) -> float:
        if not self.cfg.use_indian_charges():
            return self._brokerage()

        c = self.cfg.costs()

        brokerage = self._brokerage()
        stt = turnover * float(c["stt_pct_sell"]) if side.lower() == "sell" else 0.0
        exchange_txn = turnover * float(c["exchange_txn_pct"])
        sebi = turnover * float(c["sebi_pct"])
        stamp_duty = (
            turnover * float(c["stamp_duty_pct_buy"]) if side.lower() == "buy" else 0.0
        )
        gst = (brokerage + exchange_txn) * float(c["gst_pct"])

        return brokerage + stt + exchange_txn + sebi + stamp_duty + gst
