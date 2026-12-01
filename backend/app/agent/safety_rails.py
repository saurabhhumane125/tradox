from datetime import datetime, time, timedelta

import pytz

from app.agent.config import get_agent_config
from app.agent.kill_switch import kill_switch
from app.agent.storage import agent_storage
from app.core.logger import setup_logger
from app.feature_engine.feature_store import feature_store
from app.paper_engine.config import get_paper_config
from app.paper_engine.portfolio import portfolio_manager
from app.paper_engine.storage import paper_storage

logger = setup_logger(__name__)


class SafetyRails:
    def __init__(self):
        self.cfg = get_agent_config()
        self.paper_cfg = get_paper_config()

    def _now_ist(self) -> datetime:
        return datetime.now(pytz.timezone(self.paper_cfg.timezone()))

    def check_kill_switch(self) -> tuple[bool, str]:
        if kill_switch.is_active():
            return False, "Kill switch is ACTIVE"
        return True, "OK"

    def check_agent_enabled(self) -> tuple[bool, str]:
        if not self.cfg.enabled():
            return False, "Agent disabled in config"
        return True, "OK"

    def check_market_hours(self) -> tuple[bool, str]:
        now = self._now_ist()
        if now.weekday() >= 5:
            return False, "Weekend"

        open_str = self.paper_cfg.market_open()
        close_str = self.paper_cfg.market_close()
        oh, om = map(int, open_str.split(":"))
        ch, cm = map(int, close_str.split(":"))

        first = self.cfg.safety()["no_trade_first_minutes"]
        last = self.cfg.safety()["no_trade_last_minutes"]

        open_t = time(oh, om)
        close_t = time(ch, cm)
        cutoff_open = (
            datetime.combine(now.date(), open_t) + timedelta(minutes=first)
        ).time()
        cutoff_close = (
            datetime.combine(now.date(), close_t) - timedelta(minutes=last)
        ).time()

        cur = now.time()
        if cur < cutoff_open:
            return False, f"No trade first {first} min"
        if cur > cutoff_close:
            return False, f"No trade last {last} min"
        if cur < open_t or cur > close_t:
            return False, "Outside market hours"
        return True, "OK"

    def check_daily_loss(self) -> tuple[bool, str]:
        today = datetime.now().strftime("%Y-%m-%d")
        conn = paper_storage.get_conn()
        row = conn.execute(
            "SELECT realized_pnl FROM daily_pnl WHERE portfolio='agent' AND date=?",
            (today,),
        ).fetchone()
        conn.close()

        if not row:
            return True, "OK"

        pnl = float(row["realized_pnl"])
        if pnl >= 0:
            return True, "OK"

        initial = self.paper_cfg.initial_cash("agent")
        max_loss = initial * self.cfg.safety()["max_daily_loss_pct"]
        if abs(pnl) >= max_loss:
            return False, f"Daily loss cap hit ₹{abs(pnl):.0f} / ₹{max_loss:.0f}"
        return True, "OK"

    def check_trades_today(self) -> tuple[bool, str]:
        today = datetime.now().strftime("%Y-%m-%d")
        conn = paper_storage.get_conn()
        row = conn.execute(
            "SELECT trades_count FROM daily_pnl WHERE portfolio='agent' AND date=?",
            (today,),
        ).fetchone()
        conn.close()

        count = int(row["trades_count"]) if row else 0
        max_trades = self.cfg.safety()["max_trades_per_day"]
        if count >= max_trades:
            return False, f"Max trades/day hit ({count}/{max_trades})"
        return True, "OK"

    def check_loss_streak(self) -> tuple[bool, str]:
        conn = agent_storage.get_conn()
        row = conn.execute("SELECT * FROM loss_streak WHERE id=1").fetchone()
        conn.close()

        if not row:
            return True, "OK"

        cd = row["cooldown_until"]
        if cd:
            cd_dt = datetime.fromisoformat(cd)
            if datetime.now() < cd_dt:
                mins = int((cd_dt - datetime.now()).total_seconds() / 60)
                return False, f"Loss-streak cooldown active ({mins} min left)"
        return True, "OK"

    def record_trade_result(self, net_pnl: float):
        conn = agent_storage.get_conn()
        row = conn.execute("SELECT * FROM loss_streak WHERE id=1").fetchone()
        streak = int(row["consecutive_losses"]) if row else 0

        if net_pnl < 0:
            streak += 1
            cooldown_until = None
            required = self.cfg.safety()["consecutive_loss_cooldown_count"]
            if streak >= required:
                mins = self.cfg.safety()["consecutive_loss_cooldown_minutes"]
                cooldown_until = (datetime.now() + timedelta(minutes=mins)).isoformat()
                logger.warning(f"Loss streak reached {streak}, cooldown {mins} min")
                streak = 0
            conn.execute(
                """UPDATE loss_streak SET
                   consecutive_losses=?, last_loss_at=?, cooldown_until=?
                   WHERE id=1""",
                (streak, datetime.now().isoformat(), cooldown_until),
            )
        else:
            conn.execute(
                """UPDATE loss_streak SET
                   consecutive_losses=0, cooldown_until=NULL WHERE id=1"""
            )
        conn.commit()
        conn.close()

    def check_market_shock(self) -> tuple[bool, str]:
        # TODO Phase 12: replace with real NIFTY spike
        # For now use market_breadth from any latest feature
        try:
            df = feature_store.get_latest("RELIANCE", "day", rows=1)
            if df.is_empty() or "market_breadth" not in df.columns:
                return True, "OK"
            breadth = float(df["market_breadth"][0])
            low = self.cfg.safety()["market_shock_breadth_low"]
            high = self.cfg.safety()["market_shock_breadth_high"]
            if breadth < low or breadth > high:
                return False, f"Market shock (breadth={breadth:.2f})"
        except Exception:
            pass
        return True, "OK"

    def check_symbol_cooldown(self, symbol: str) -> tuple[bool, str]:
        conn = agent_storage.get_conn()
        row = conn.execute(
            "SELECT until_ts FROM symbol_cooldowns WHERE symbol=?",
            (symbol.upper(),),
        ).fetchone()
        conn.close()

        if not row:
            return True, "OK"

        until = datetime.fromisoformat(row["until_ts"])
        if datetime.now() < until:
            mins = int((until - datetime.now()).total_seconds() / 60)
            return False, f"{symbol} cooldown ({mins}m left)"
        return True, "OK"

    def set_symbol_cooldown(self, symbol: str):
        mins = self.cfg.cooldown_minutes()
        until = (datetime.now() + timedelta(minutes=mins)).isoformat()
        conn = agent_storage.get_conn()
        conn.execute(
            """INSERT INTO symbol_cooldowns (symbol, until_ts) VALUES (?,?)
               ON CONFLICT(symbol) DO UPDATE SET until_ts=excluded.until_ts""",
            (symbol.upper(), until),
        )
        conn.commit()
        conn.close()

    def check_exposure(self, add_value: float = 0.0) -> tuple[bool, str]:
        snap = portfolio_manager.snapshot("agent", {})
        equity = snap["equity"]
        if equity <= 0:
            return False, "No equity"

        current_exposure = snap["positions_value"]
        max_exp = equity * self.cfg.max_exposure_pct()
        if (current_exposure + add_value) > max_exp:
            return False, f"Exposure exceeds {self.cfg.max_exposure_pct() * 100:.0f}%"
        return True, "OK"

    def preflight(
        self,
        symbol: str,
        add_value: float = 0.0,
        skip_market_hours: bool = False,
    ) -> tuple[bool, str]:
        for fn, args in [
            (self.check_kill_switch, ()),
            (self.check_agent_enabled, ()),
            (self.check_daily_loss, ()),
            (self.check_trades_today, ()),
            (self.check_loss_streak, ()),
            (self.check_market_shock, ()),
            (self.check_symbol_cooldown, (symbol,)),
            (self.check_exposure, (add_value,)),
        ]:
            ok, msg = fn(*args)
            if not ok:
                return False, msg

        if not skip_market_hours:
            ok, msg = self.check_market_hours()
            if not ok:
                return False, msg

        return True, "OK"


safety_rails = SafetyRails()
