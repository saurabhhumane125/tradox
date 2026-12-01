from app.agent.config import get_agent_config
from app.agent.kelly_calculator import kelly_calculator
from app.core.logger import setup_logger
from app.data_engine.storage.options_store import options_store
from app.paper_engine.portfolio import portfolio_manager

logger = setup_logger(__name__)


class PositionSizer:
    """
    Kelly-based sizing with vol + IV adjustments.
    Falls back to config risk_per_trade if Kelly unavailable.
    """

    IV_RANK_HIGH = 70  # scale down when IV rank > this

    def __init__(self):
        self.cfg = get_agent_config()

    def _iv_dampener(self, symbol: str) -> float:
        """Reduce size when options IV is elevated. Returns multiplier 0.5-1.0."""
        try:
            snap = options_store.get_latest_snapshot(symbol)
            if not snap:
                return 1.0
            iv = snap.get("atm_iv")
            if not iv:
                return 1.0
            if iv > 40:
                return 0.5
            if iv > 30:
                return 0.7
            if iv > 22:
                return 0.85
            return 1.0
        except Exception:
            return 1.0

    def _vol_dampener(self, atr_ratio: float | None) -> float:
        """Reduce size when ATR/price ratio is high (choppy)."""
        if not atr_ratio or atr_ratio <= 0:
            return 1.0
        if atr_ratio > 0.03:
            return 0.6
        if atr_ratio > 0.02:
            return 0.8
        return 1.0

    def calculate(
        self,
        price: float,
        stop_loss: float,
        symbol: str = "",
        atr_ratio: float | None = None,
    ) -> dict:
        snap = portfolio_manager.snapshot("agent", {})
        equity = snap["equity"]

        if equity <= 0 or price <= 0 or stop_loss <= 0:
            return {"quantity": 0, "position_value": 0, "reason": "invalid inputs"}

        # Kelly fraction (with fallback baked in)
        kelly = kelly_calculator.calculate("agent")
        base_fraction = float(kelly["fraction"])

        # Dampeners
        iv_mult = self._iv_dampener(symbol)
        vol_mult = self._vol_dampener(atr_ratio)
        adj_fraction = base_fraction * iv_mult * vol_mult

        risk_amount = equity * adj_fraction
        risk_per_share = abs(price - stop_loss)
        if risk_per_share <= 0:
            return {"quantity": 0, "position_value": 0, "reason": "zero risk per share"}

        qty_by_risk = int(risk_amount / risk_per_share)
        max_pos_value = equity * self.cfg.max_position_pct()
        qty_by_cap = int(max_pos_value / price)

        qty = max(0, min(qty_by_risk, qty_by_cap))
        position_value = qty * price

        return {
            "quantity": qty,
            "position_value": round(position_value, 2),
            "risk_amount": round(risk_amount, 2),
            "risk_per_share": round(risk_per_share, 2),
            "cap_qty": qty_by_cap,
            "risk_qty": qty_by_risk,
            "kelly": kelly,
            "iv_dampener": iv_mult,
            "vol_dampener": vol_mult,
            "final_fraction": round(adj_fraction, 4),
        }


position_sizer = PositionSizer()
