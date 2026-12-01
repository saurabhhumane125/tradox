# backend/app/agent/portfolio/leverage_engine.py
"""
Phase 20A — Leverage Engine, Portfolio Heat, Compounding, DD Recovery, Tax.
Regime-adjusted leverage. MIS intraday 5x, MTF swing 3x.
Portfolio heat cap. Auto-compounding. Drawdown circuit breaker.
Tax-loss harvesting (STCG 20%, LTCG 12.5% above 1.25L).
"""

import sqlite3
from datetime import date
from pathlib import Path

from app.core.config import get_settings, load_yaml_config
from app.core.logger import setup_logger
from app.data_engine.alternative.global_macro import global_macro

logger = setup_logger(__name__)


class LeverageEngine:
    """
    Regime-adjusted leverage with safety rails.
    Intraday MIS: up to 5x (broker default)
    Swing MTF: up to 3x (Margin Trading Facility)
    Bear regime: max 1x (cash only)
    """

    LEVERAGE_CAPS = {
        "BULLISH": {"intraday": 3.0, "swing": 2.0},
        "NEUTRAL": {"intraday": 2.0, "swing": 1.5},
        "BEARISH": {"intraday": 1.0, "swing": 1.0},
    }

    def __init__(self):
        cfg = load_yaml_config("agent_config.yaml")
        lev_cfg = cfg.get("leverage", {})
        self.max_intraday = lev_cfg.get("max_intraday", 3.0)
        self.max_swing = lev_cfg.get("max_swing", 2.0)
        self.dd_circuit_breaker = lev_cfg.get("dd_circuit_breaker_pct", -8.0)
        self.heat_cap = lev_cfg.get("portfolio_heat_cap_pct", 6.0)

    def get_leverage(self, trade_type: str = "swing") -> float:
        macro = global_macro.get_latest_regime()
        regime = macro.get("regime", "NEUTRAL")
        caps = self.LEVERAGE_CAPS.get(regime, self.LEVERAGE_CAPS["NEUTRAL"])
        base = caps.get(trade_type, 1.0)
        return min(
            base, self.max_intraday if trade_type == "intraday" else self.max_swing
        )


class PortfolioHeatManager:
    """
    Tracks total portfolio risk exposure (heat).
    Heat = sum of (position_risk_pct) across all open positions.
    Cap at 6% default (quarter-Kelly on 5 positions × 2% each ≈ 5%).
    """

    def __init__(self):
        cfg = load_yaml_config("agent_config.yaml")
        self.heat_cap = cfg.get("leverage", {}).get("portfolio_heat_cap_pct", 6.0)
        self.max_correlation = cfg.get("leverage", {}).get(
            "max_sector_correlation", 0.7
        )

    def calculate_heat(self, positions: list[dict], capital: float) -> dict:
        if not positions or capital <= 0:
            return {"total_heat_pct": 0.0, "within_cap": True, "positions": []}

        total_heat = 0.0
        pos_details = []
        sector_exposure: dict[str, float] = {}

        for pos in positions:
            entry = float(pos.get("entry_price", 0))
            sl = float(pos.get("sl", entry))
            qty = int(pos.get("qty", 0))
            sector = str(pos.get("sector", "UNKNOWN"))
            risk_per_share = abs(entry - sl)
            risk_inr = risk_per_share * qty
            risk_pct = (risk_inr / capital) * 100.0
            total_heat += risk_pct

            sector_exposure[sector] = sector_exposure.get(sector, 0.0) + risk_pct
            pos_details.append(
                {
                    "symbol": pos.get("symbol", ""),
                    "risk_pct": round(risk_pct, 2),
                    "sector": sector,
                }
            )

        return {
            "total_heat_pct": round(total_heat, 2),
            "within_cap": total_heat <= self.heat_cap,
            "sector_exposure": {k: round(v, 2) for k, v in sector_exposure.items()},
            "positions": pos_details,
        }

    def can_add_position(
        self, positions: list[dict], capital: float, new_risk_pct: float
    ) -> bool:
        heat = self.calculate_heat(positions, capital)
        return (
            heat["within_cap"]
            and (heat["total_heat_pct"] + new_risk_pct) <= self.heat_cap
        )


class CompoundingEngine:
    """
    Auto-compounding with drawdown circuit breaker.
    Geometric growth: reinvest profits into position sizing.
    DD Recovery: reduce risk by 50% when DD exceeds threshold.
    """

    def __init__(self):
        cfg = load_yaml_config("agent_config.yaml")
        self.initial_capital = cfg.get("capital", {}).get("initial_cash", 100000)
        self.dd_breaker = cfg.get("leverage", {}).get("dd_circuit_breaker_pct", -8.0)
        self.db_path = Path(get_settings().sqlite_db_path).parent / "compounding.db"
        self._init_db()

    def _init_db(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS equity_snapshots (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                date TEXT UNIQUE,
                equity REAL,
                peak_equity REAL,
                drawdown_pct REAL,
                risk_multiplier REAL,
                mode TEXT
            );
        """)
        conn.commit()
        conn.close()

    def get_effective_capital(self, current_equity: float) -> dict:
        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        peak_row = conn.execute(
            "SELECT MAX(peak_equity) as peak FROM equity_snapshots"
        ).fetchone()
        conn.close()

        peak = (
            float(peak_row["peak"])
            if peak_row and peak_row["peak"]
            else self.initial_capital
        )
        peak = max(peak, current_equity)
        dd_pct = ((current_equity - peak) / peak) * 100.0 if peak > 0 else 0.0

        # DD Recovery Mode
        if dd_pct <= self.dd_breaker:
            mode = "RECOVERY"
            risk_mult = 0.5
        elif dd_pct <= self.dd_breaker / 2:
            mode = "CAUTIOUS"
            risk_mult = 0.75
        else:
            mode = "GROWTH"
            risk_mult = 1.0

        # Save snapshot
        conn = sqlite3.connect(self.db_path)
        conn.execute(
            """
            INSERT OR REPLACE INTO equity_snapshots
            (date, equity, peak_equity, drawdown_pct, risk_multiplier, mode)
            VALUES (?, ?, ?, ?, ?, ?)
        """,
            (
                date.today().isoformat(),
                current_equity,
                peak,
                round(dd_pct, 2),
                risk_mult,
                mode,
            ),
        )
        conn.commit()
        conn.close()

        return {
            "current_equity": round(current_equity, 2),
            "peak_equity": round(peak, 2),
            "drawdown_pct": round(dd_pct, 2),
            "risk_multiplier": risk_mult,
            "mode": mode,
            "effective_capital": round(current_equity * risk_mult, 2),
        }


class TaxOptimizer:
    """
    Indian tax-aware position management.
    STCG: 20% (held < 12 months)
    LTCG: 12.5% above ₹1,25,000 exemption (held >= 12 months)
    Tax-loss harvesting: realize losses to offset gains.
    """

    STCG_RATE = 0.20
    LTCG_RATE = 0.125
    LTCG_EXEMPTION = 125000

    def __init__(self):
        self.db_path = Path(get_settings().sqlite_db_path).parent / "compounding.db"

    def calculate_tax_impact(self, trades: list[dict]) -> dict:
        stcg_gains = 0.0
        stcg_losses = 0.0
        ltcg_gains = 0.0
        harvestable_losses = 0.0

        for t in trades:
            pnl = float(t.get("pnl_net", 0))
            hold_days = int(t.get("hold_days", 0))
            is_long = hold_days >= 365

            if is_long:
                if pnl > 0:
                    ltcg_gains += pnl
            else:
                if pnl > 0:
                    stcg_gains += pnl
                else:
                    stcg_losses += abs(pnl)
                    harvestable_losses += abs(pnl)

        net_stcg = max(0, stcg_gains - stcg_losses)
        stcg_tax = net_stcg * self.STCG_RATE
        taxable_ltcg = max(0, ltcg_gains - self.LTCG_EXEMPTION)
        ltcg_tax = taxable_ltcg * self.LTCG_RATE

        return {
            "stcg_gains": round(stcg_gains, 2),
            "stcg_losses": round(stcg_losses, 2),
            "net_stcg_taxable": round(net_stcg, 2),
            "stcg_tax": round(stcg_tax, 2),
            "ltcg_gains": round(ltcg_gains, 2),
            "ltcg_tax": round(ltcg_tax, 2),
            "total_tax": round(stcg_tax + ltcg_tax, 2),
            "harvestable_losses": round(harvestable_losses, 2),
            "tax_savings_from_harvest": round(harvestable_losses * self.STCG_RATE, 2),
        }


leverage_engine = LeverageEngine()
heat_manager = PortfolioHeatManager()
compounding_engine = CompoundingEngine()
tax_optimizer = TaxOptimizer()
