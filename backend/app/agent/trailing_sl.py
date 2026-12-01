from app.agent.config import get_agent_config
from app.core.logger import setup_logger
from app.paper_engine.portfolio import portfolio_manager
from app.paper_engine.storage import paper_storage

logger = setup_logger(__name__)


class TrailingSLManager:
    """
    Monotonic trailing SL:
    - trigger_advance_pct: how much profit before SL trails
    - step_lock_pct: how much below current SL is moved to
    - never_widen: SL only moves UP for long positions
    """

    def __init__(self):
        self.cfg = get_agent_config()

    def update_position(
        self,
        portfolio: str,
        symbol: str,
        current_price: float,
    ) -> dict:
        t = self.cfg.trailing()
        if not t.get("enabled"):
            return {"updated": False, "reason": "trailing disabled"}

        pos = portfolio_manager.get_position(portfolio, symbol)
        if not pos:
            return {"updated": False, "reason": "no position"}

        entry = float(pos["avg_price"])
        sl = float(pos["stop_loss"]) if pos["stop_loss"] else None

        # Only for LONG positions
        if pos["qty"] <= 0 or entry <= 0 or sl is None:
            return {"updated": False, "reason": "not eligible"}

        trigger_pct = float(t["trigger_advance_pct"])
        step_pct = float(t["step_lock_pct"])
        never_widen = bool(t["never_widen"])

        gain_pct = (current_price - entry) / entry
        if gain_pct < trigger_pct:
            return {
                "updated": False,
                "reason": f"gain {gain_pct * 100:.2f}% below trigger",
            }

        # Lock SL at current_price - step_pct
        new_sl = current_price * (1 - step_pct)

        if never_widen and new_sl <= sl:
            return {"updated": False, "reason": "no upward move"}

        new_sl = round(new_sl, 2)
        conn = paper_storage.get_conn()
        conn.execute(
            "UPDATE positions SET stop_loss=? WHERE portfolio=? AND symbol=?",
            (new_sl, portfolio, symbol),
        )
        conn.commit()
        conn.close()

        logger.info(
            f"[TRAIL] {symbol} SL {sl:.2f} → {new_sl:.2f} "
            f"(price={current_price:.2f}, gain={gain_pct * 100:.2f}%)"
        )
        return {"updated": True, "old_sl": sl, "new_sl": new_sl}


trailing_sl_manager = TrailingSLManager()
