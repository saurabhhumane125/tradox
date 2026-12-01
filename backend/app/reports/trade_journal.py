# backend/app/reports/trade_journal.py
"""
Phase 20B — Automated Trade Journal Exporter.
CSV + JSON exports with tax annotations.
"""

import csv
import json
from datetime import datetime
from pathlib import Path

from app.agent.portfolio.leverage_engine import tax_optimizer
from app.core.logger import setup_logger

logger = setup_logger(__name__)


class TradeJournal:
    def __init__(self):
        self.export_dir = Path("D:/tradox/data/exports")
        self.export_dir.mkdir(parents=True, exist_ok=True)

    def export_csv(self, trades: list[dict], label: str = "swing") -> str:
        if not trades:
            return ""
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = self.export_dir / f"journal_{label}_{ts}.csv"

        headers = [
            "Symbol",
            "Entry Date",
            "Exit Date",
            "Direction",
            "Entry",
            "Exit",
            "Qty",
            "Leverage",
            "PnL Net",
            "Result",
            "Type",
            "Hold Days",
            "Tax Type",
            "Tax Rate",
        ]

        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(headers)
            for t in trades:
                hold = int(t.get("hold_days", 0))
                tax_type = "LTCG" if hold >= 365 else "STCG"
                tax_rate = "12.5%" if tax_type == "LTCG" else "20%"
                writer.writerow(
                    [
                        t.get("symbol", ""),
                        t.get("entry_date", ""),
                        t.get("exit_date", ""),
                        t.get("direction", "BUY"),
                        t.get("entry", 0),
                        t.get("exit", 0),
                        t.get("qty", 0),
                        t.get("leverage", 1.0),
                        t.get("pnl_net", 0),
                        t.get("result", ""),
                        t.get("type", ""),
                        hold,
                        tax_type,
                        tax_rate,
                    ]
                )

        logger.info(f"Journal exported: {path}")
        return str(path)

    def generate_full_report(self, trades: list[dict], equity: float) -> str:
        tax = tax_optimizer.calculate_tax_impact(trades)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        path = self.export_dir / f"full_report_{ts}.json"

        report = {
            "generated_at": datetime.now().isoformat(),
            "current_equity": equity,
            "total_trades": len(trades),
            "tax_summary": tax,
            "trades": trades,
        }

        with open(path, "w") as f:
            json.dump(report, f, indent=2, default=str)

        logger.info(f"Full report: {path}")
        return str(path)


trade_journal = TradeJournal()
