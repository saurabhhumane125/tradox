import json
import smtplib
from datetime import datetime
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from pathlib import Path

from app.core.config import load_yaml_config
from app.core.logger import setup_logger
from app.data_engine.storage.fii_dii_store import fii_dii_store
from app.data_engine.storage.sector_store import sector_store
from app.paper_engine.performance_tracker import performance_tracker
from app.reports.tax_calculator import tax_calculator

logger = setup_logger(__name__)


class WeeklyReport:
    def __init__(self):
        cfg = load_yaml_config("reports_config.yaml")
        self.rcfg = cfg["reports"]["weekly"]
        self.ecfg = cfg["reports"]["email"]
        self.out_dir = Path(self.rcfg["output_dir"])
        self.out_dir.mkdir(parents=True, exist_ok=True)

    def _build_portfolio_block(self, portfolio: str) -> dict:
        perf = performance_tracker.summary(portfolio)
        pnl_daily = performance_tracker.get_daily_pnl(portfolio, days=7)
        tax = tax_calculator.calculate(portfolio)
        return {
            "portfolio": portfolio,
            "performance": perf,
            "daily_pnl_last_7": pnl_daily,
            "tax_fy": tax,
        }

    def _market_block(self) -> dict:
        return {
            "fii_dii_latest": fii_dii_store.get_latest(),
            "fii_dii_last_5": fii_dii_store.get_history(days=5),
            "sector_top_bottom": sector_store.get_latest()[:15],
        }

    def build_json(self) -> dict:
        blocks = [self._build_portfolio_block(p) for p in self.rcfg["portfolios"]]
        return {
            "generated_at": datetime.utcnow().isoformat(),
            "market": self._market_block(),
            "portfolios": blocks,
        }

    def _html_render(self, data: dict) -> str:
        def fmt(x, d=2):
            try:
                return f"{float(x):,.{d}f}"
            except Exception:
                return str(x)

        def row(k, v):
            return f"<tr><td style='padding:4px 10px;color:#8B92A5'>{k}</td><td style='padding:4px 10px;color:#E8EAED;font-family:monospace'>{v}</td></tr>"

        parts = [
            f"""<html><body style="font-family:Arial,sans-serif;background:#0D0F14;color:#E8EAED;padding:20px">
        <h1 style="color:#6C63FF">Tradox Weekly Report</h1>
        <p style="color:#8B92A5">Generated: {data["generated_at"]}</p>"""
        ]

        m = data["market"]
        f = m.get("fii_dii_latest") or {}
        parts.append(f"""<h2>Market Overview</h2>
        <table style='border-collapse:collapse'>
        {row("FII cash net", "₹" + fmt(f.get("fii_cash_net", 0)) + " cr")}
        {row("DII cash net", "₹" + fmt(f.get("dii_cash_net", 0)) + " cr")}
        </table>""")

        parts.append(
            "<h3>Sector Ranking</h3><table style='border-collapse:collapse'><tr><th style='padding:4px 10px;color:#4A5068;text-align:left'>Sector</th><th style='padding:4px 10px;color:#4A5068'>1D%</th><th style='padding:4px 10px;color:#4A5068'>Score</th></tr>"
        )
        for s in m.get("sector_top_bottom", []):
            color = "#00D4AA" if float(s.get("pct_change_1d") or 0) >= 0 else "#FF4D6A"
            parts.append(
                f"<tr><td style='padding:4px 10px'>{s['sector']}</td><td style='padding:4px 10px;color:{color};font-family:monospace'>{fmt(s.get('pct_change_1d'))}%</td><td style='padding:4px 10px;font-family:monospace'>{fmt(s.get('rank_score'))}</td></tr>"
            )
        parts.append("</table>")

        for p in data["portfolios"]:
            perf = p["performance"]
            tax = p["tax_fy"]
            tot = tax["totals"]
            parts.append(f"""<h2 style='margin-top:24px'>Portfolio: {p["portfolio"].upper()}</h2>
            <table style='border-collapse:collapse'>
            {row("Trades", perf.get("total_trades", 0))}
            {row("Win rate", fmt(perf.get("win_rate", 0) * 100, 1) + "%")}
            {row("Net P&L", "₹" + fmt(perf.get("net_pnl", 0)))}
            {row("Sharpe", fmt(perf.get("sharpe", 0)))}
            {row("Max DD", fmt(perf.get("max_drawdown_pct", 0)) + "%")}
            {row("Return", fmt(perf.get("total_return_pct", 0)) + "%")}
            </table>
            <h3>Tax (FY {tax["financial_year"]})</h3>
            <table style='border-collapse:collapse'>
            {row("Gross gain", "₹" + fmt(tot["gross_gain"]))}
            {row("Fees paid", "₹" + fmt(tot["fees_paid"]))}
            {row("Total tax", "₹" + fmt(tot["total_tax"]))}
            {row("Net after tax", "₹" + fmt(tot["net_after_tax"]))}
            </table>""")

        parts.append("</body></html>")
        return "".join(parts)

    def generate(self) -> dict:
        data = self.build_json()
        ts = datetime.now().strftime("%Y%m%d_%H%M")
        json_path = self.out_dir / f"weekly_{ts}.json"
        html_path = self.out_dir / f"weekly_{ts}.html"
        json_path.write_text(json.dumps(data, indent=2))
        html_path.write_text(self._html_render(data), encoding="utf-8")
        logger.info(f"Weekly report generated: {html_path}")
        return {"json": str(json_path), "html": str(html_path), "data": data}

    def email_last(self) -> dict:
        if not self.ecfg.get("enabled"):
            return {"sent": False, "reason": "email disabled"}
        import os

        files = sorted(self.out_dir.glob("weekly_*.html"), reverse=True)
        if not files:
            return {"sent": False, "reason": "no report"}
        html = files[0].read_text(encoding="utf-8")
        try:
            msg = MIMEMultipart("alternative")
            msg["Subject"] = "Tradox Weekly Report"
            msg["From"] = self.ecfg["from_addr"]
            msg["To"] = ", ".join(self.ecfg["to_addrs"])
            msg.attach(MIMEText(html, "html"))
            pw = os.getenv(self.ecfg["smtp_pass_env"], "")
            with smtplib.SMTP(
                self.ecfg["smtp_host"], int(self.ecfg["smtp_port"])
            ) as srv:
                srv.starttls()
                srv.login(self.ecfg["smtp_user"], pw)
                srv.sendmail(
                    self.ecfg["from_addr"], self.ecfg["to_addrs"], msg.as_string()
                )
            return {"sent": True, "file": str(files[0])}
        except Exception as e:
            logger.error(f"email send failed: {e}")
            return {"sent": False, "reason": str(e)}


weekly_report = WeeklyReport()
