from datetime import datetime

from app.agent.gate_check import gate_check
from app.agent.kill_switch import kill_switch
from app.core.logger import setup_logger
from app.data_engine.broker.upstox_auth import upstox_auth
from app.live_engine.config import get_live_config
from app.live_engine.storage import live_storage

logger = setup_logger(__name__)


class LivePreflight:
    """3-layer confirmation for live orders."""

    def __init__(self):
        self.cfg = get_live_config()

    def _get_first_trade_state_today(self) -> bool:
        today = datetime.now().strftime("%Y-%m-%d")
        conn = live_storage.get_conn()
        row = conn.execute(
            """SELECT COUNT(*) c FROM live_orders
               WHERE date(created_at)=? AND dry_run=0""",
            (today,),
        ).fetchone()
        conn.close()
        return (row["c"] if row else 0) == 0

    def _current_live_exposure(self) -> float:
        conn = live_storage.get_conn()
        rows = conn.execute("SELECT qty, avg_price FROM live_positions").fetchall()
        conn.close()
        return sum((r["qty"] or 0) * (r["avg_price"] or 0) for r in rows)

    def evaluate(
        self,
        symbol: str,
        side: str,
        quantity: int,
        price: float,
        confirmed_by_user: bool = False,
    ) -> tuple[bool, str, dict]:
        ctx = {}

        # 1. Live enabled
        if not self.cfg.enabled():
            return False, "Live trading disabled", ctx

        # 2. Token valid
        if not upstox_auth.is_token_valid():
            return False, "Upstox token invalid — re-auth needed", ctx

        # 3. Kill switch
        if self.cfg.block_on_kill_switch() and kill_switch.is_active():
            return False, "Kill switch active", ctx

        # 4. Agent gate check (only if gate enforcement enabled)
        if self.cfg.block_if_gate_failed():
            gate = gate_check.evaluate()
            ctx["gate"] = gate
            if not gate["passed"]:
                return False, "Agent gate check not passed", ctx

        # 5. Order value cap
        order_value = quantity * price
        if order_value > self.cfg.max_order_value():
            return (
                False,
                (
                    f"Order value ₹{order_value:.0f} exceeds cap "
                    f"₹{self.cfg.max_order_value():.0f}"
                ),
                ctx,
            )

        # 6. Live capital cap (total exposure + new order)
        exposure = self._current_live_exposure()
        cap = self.cfg.max_live_capital()
        if (exposure + order_value) > cap:
            return (
                False,
                (
                    f"Total exposure ₹{(exposure + order_value):.0f} exceeds "
                    f"cap ₹{cap:.0f}"
                ),
                ctx,
            )

        # 7. First trade of day confirmation
        if (
            self.cfg.require_first_trade_confirmation()
            and side.upper() == "BUY"
            and self._get_first_trade_state_today()
            and not confirmed_by_user
        ):
            return (
                False,
                "First trade of day requires user confirmation",
                {
                    **ctx,
                    "requires_confirmation": True,
                },
            )

        return True, "OK", ctx


live_preflight = LivePreflight()
