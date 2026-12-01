from app.paper_engine.config import get_paper_config


class CostSimulator:
    def __init__(self):
        self.cfg = get_paper_config()

    def calculate(self, side: str, turnover: float) -> float:
        brokerage = self.cfg.brokerage()

        if not self.cfg.use_indian_charges():
            return brokerage

        c = self.cfg.costs()
        side_l = side.lower()

        stt = turnover * float(c["stt_pct_sell"]) if side_l == "sell" else 0.0
        exchange_txn = turnover * float(c["exchange_txn_pct"])
        sebi = turnover * float(c["sebi_pct"])
        stamp_duty = (
            turnover * float(c["stamp_duty_pct_buy"]) if side_l == "buy" else 0.0
        )
        gst = (brokerage + exchange_txn) * float(c["gst_pct"])

        return brokerage + stt + exchange_txn + sebi + stamp_duty + gst


cost_simulator = CostSimulator()
