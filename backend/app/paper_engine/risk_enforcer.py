from datetime import datetime, time

import pytz

from app.core.logger import setup_logger
from app.paper_engine.config import get_paper_config
from app.paper_engine.portfolio import portfolio_manager
from app.paper_engine.storage import paper_storage

logger = setup_logger(__name__)


class RiskEnforcer:
    def __init__(self):
        self.cfg = get_paper_config()

    def _now_ist(self) -> datetime:
        tz = pytz.timezone(self.cfg.timezone())
        return datetime.now(tz)

    def _parse_time(self, s: str) -> time:
        h, m = map(int, s.split(":"))
        return time(h, m)

    def check_market_hours(self) -> tuple[bool, str]:
        now = self._now_ist()
        weekday = now.weekday()
        if weekday >= 5:
            return False, "Market closed (weekend)"

        open_t = self._parse_time(self.cfg.market_open())
        close_t = self._parse_time(self.cfg.market_close())
        current = now.time()

        if current < open_t or current > close_t:
            return False, "Market closed (outside hours)"

        # No trade first N min
        no_first = self.cfg.no_trade_first_minutes()
        cutoff_open = time(open_t.hour, open_t.minute + no_first)
        if current < cutoff_open:
            return False, f"No trade in first {no_first} min"

        # No trade last N min
        no_last = self.cfg.no_trade_last_minutes()
        cutoff_close_min = close_t.minute - no_last
        cutoff_close_hour = close_t.hour
        if cutoff_close_min < 0:
            cutoff_close_min += 60
            cutoff_close_hour -= 1
        cutoff_close = time(cutoff_close_hour, cutoff_close_min)
        if current > cutoff_close:
            return False, f"No trade in last {no_last} min"

        return True, "OK"

    def check_max_positions(self, portfolio: str) -> tuple[bool, str]:
        # Manual research may hold any number of symbols. Cash and sizing
        # checks still run independently for each buy order.
        if portfolio.strip().lower() == "manual":
            return True, "OK"
        positions = portfolio_manager.get_positions(portfolio)
        limit = self.cfg.max_open_positions()
        if len(positions) >= limit:
            return False, f"Max open positions reached ({limit})"
        return True, "OK"

    def check_position_size(
        self, portfolio: str, price: float, qty: int
    ) -> tuple[bool, str]:
        if portfolio.strip().lower() == "manual":
            return True, "OK"
        snap = portfolio_manager.snapshot(portfolio, {})
        equity = snap["equity"]
        if equity <= 0:
            return False, "No equity"

        position_value = price * qty
        max_value = equity * self.cfg.max_position_pct()
        if position_value > max_value:
            return (
                False,
                f"Position exceeds max size ({self.cfg.max_position_pct() * 100:.0f}%)",
            )
        return True, "OK"

    def check_cash(self, portfolio: str, cost: float) -> tuple[bool, str]:
        cash = portfolio_manager.get_cash(portfolio)
        if cost > cash:
            return False, f"Insufficient cash (need ₹{cost:.0f}, have ₹{cash:.0f})"
        return True, "OK"

    def check_daily_loss(self, portfolio: str) -> tuple[bool, str]:
        if portfolio.strip().lower() == "manual":
            return True, "OK"
        conn = paper_storage.get_conn()
        today = datetime.now().strftime("%Y-%m-%d")
        row = conn.execute(
            "SELECT realized_pnl FROM daily_pnl WHERE portfolio=? AND date=?",
            (portfolio, today),
        ).fetchone()
        conn.close()

        if not row:
            return True, "OK"

        daily_pnl = float(row["realized_pnl"])
        if daily_pnl >= 0:
            return True, "OK"

        pf = portfolio_manager.ensure(portfolio)
        initial = self.cfg.initial_cash(portfolio)
        max_loss = initial * self.cfg.max_daily_loss_pct()

        if abs(daily_pnl) >= max_loss:
            return (
                False,
                f"Daily loss limit hit (₹{abs(daily_pnl):.0f} / ₹{max_loss:.0f})",
            )
        return True, "OK"

    def check_agent_permission(self, portfolio: str) -> tuple[bool, str]:
        # if portfolio == "agent" and not self.cfg.agent_enabled():
        # return False, "Agent trading disabled (Phase 10 gate not passed)"
        return True, "OK"

    def check_all(
        self,
        portfolio: str,
        price: float,
        qty: int,
        cost: float,
        skip_market_hours: bool = False,
    ) -> tuple[bool, str]:
        ok, msg = self.check_agent_permission(portfolio)
        if not ok:
            return ok, msg

        if not skip_market_hours:
            ok, msg = self.check_market_hours()
            if not ok:
                return ok, msg

        ok, msg = self.check_daily_loss(portfolio)
        if not ok:
            return ok, msg

        ok, msg = self.check_max_positions(portfolio)
        if not ok:
            return ok, msg

        ok, msg = self.check_position_size(portfolio, price, qty)
        if not ok:
            return ok, msg

        ok, msg = self.check_cash(portfolio, cost)
        if not ok:
            return ok, msg

        return True, "OK"


risk_enforcer = RiskEnforcer()
