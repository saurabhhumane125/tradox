from datetime import date, datetime

from app.core.config import load_yaml_config
from app.core.logger import setup_logger
from app.paper_engine.storage import paper_storage

logger = setup_logger(__name__)


class IndianTaxCalculator:
    """
    Computes STCG / LTCG / intraday speculative gains for Indian equities.
    Uses trade history from paper_engine (works for real trades too — same schema).
    """

    def __init__(self):
        cfg = load_yaml_config("reports_config.yaml")["tax"]
        self.stcg_pct = float(cfg["stcg_pct"])
        self.ltcg_pct = float(cfg["ltcg_pct"])
        self.ltcg_exempt = float(cfg["ltcg_exemption_inr"])
        self.ltcg_hold_days = int(cfg["ltcg_holding_days"])
        self.intraday_pct = float(cfg["intraday_slab_default_pct"])
        self.fy_start_month = int(cfg["finyear_start_month"])

    def _fy_bounds(self, ref: date | None = None) -> tuple[date, date]:

        ref = ref or date.today()
        y = ref.year if ref.month >= self.fy_start_month else ref.year - 1
        start = date(y, self.fy_start_month, 1)
        end = date(y + 1, self.fy_start_month, 1)
        return start, end

    def _load_trades(self, portfolio: str, start: date, end: date) -> list[dict]:
        conn = paper_storage.get_conn()
        rows = conn.execute(
            """SELECT * FROM trades
               WHERE portfolio=? AND date(exit_time) >= ? AND date(exit_time) < ?
               ORDER BY exit_time ASC""",
            (portfolio, start.isoformat(), end.isoformat()),
        ).fetchall()
        conn.close()
        return [dict(r) for r in rows]

    def _classify(self, entry_time: str, exit_time: str) -> str:
        try:
            e_in = datetime.fromisoformat(entry_time)
            e_out = datetime.fromisoformat(exit_time)
        except Exception:
            return "stcg"
        if e_in.date() == e_out.date():
            return "intraday"
        held = (e_out.date() - e_in.date()).days
        return "ltcg" if held >= self.ltcg_hold_days else "stcg"

    def calculate(
        self, portfolio: str = "manual", ref_date: date | None = None
    ) -> dict:

        start, end = self._fy_bounds(ref_date)
        trades = self._load_trades(portfolio, start, end)

        intraday_gains = 0.0
        stcg_gains = 0.0
        ltcg_gains = 0.0
        intraday_n = stcg_n = ltcg_n = 0
        fees_total = 0.0

        for t in trades:
            pnl = float(t.get("net_pnl") or 0)
            fees_total += float(t.get("fees") or 0)
            kind = self._classify(t.get("entry_time") or "", t.get("exit_time") or "")
            if kind == "intraday":
                intraday_gains += pnl
                intraday_n += 1
            elif kind == "stcg":
                stcg_gains += pnl
                stcg_n += 1
            else:
                ltcg_gains += pnl
                ltcg_n += 1

        # Taxes
        intraday_tax = max(0.0, intraday_gains) * self.intraday_pct / 100
        stcg_tax = max(0.0, stcg_gains) * self.stcg_pct / 100
        ltcg_taxable = max(0.0, ltcg_gains - self.ltcg_exempt)
        ltcg_tax = ltcg_taxable * self.ltcg_pct / 100

        total_gains = intraday_gains + stcg_gains + ltcg_gains
        total_tax = intraday_tax + stcg_tax + ltcg_tax
        net_after_tax = total_gains - total_tax

        return {
            "portfolio": portfolio,
            "financial_year": f"{start.year}-{end.year}",
            "period": {"from": start.isoformat(), "to": end.isoformat()},
            "trades_counted": len(trades),
            "breakdown": {
                "intraday": {
                    "n": intraday_n,
                    "gain": round(intraday_gains, 2),
                    "tax_pct": self.intraday_pct,
                    "tax": round(intraday_tax, 2),
                },
                "stcg": {
                    "n": stcg_n,
                    "gain": round(stcg_gains, 2),
                    "tax_pct": self.stcg_pct,
                    "tax": round(stcg_tax, 2),
                },
                "ltcg": {
                    "n": ltcg_n,
                    "gain": round(ltcg_gains, 2),
                    "exemption": self.ltcg_exempt,
                    "taxable": round(ltcg_taxable, 2),
                    "tax_pct": self.ltcg_pct,
                    "tax": round(ltcg_tax, 2),
                },
            },
            "totals": {
                "gross_gain": round(total_gains, 2),
                "fees_paid": round(fees_total, 2),
                "total_tax": round(total_tax, 2),
                "net_after_tax": round(net_after_tax, 2),
            },
            "notes": [
                "Intraday treated as speculative — added to income (30% default marginal).",
                "STCG on listed equity: 20% (Section 111A).",
                "LTCG > 1L exempt; above taxed at 12.5% (Section 112A).",
                "Fees include brokerage, STT, GST, exchange charges (per paper_engine cost_simulator).",
            ],
        }


tax_calculator = IndianTaxCalculator()
