from app.core.config import load_yaml_config
from app.core.logger import setup_logger
from app.feature_engine.features.event_flags import event_flags

logger = setup_logger(__name__)


class EventGuard:
    """
    Blocks or size-reduces trades based on event proximity.
    Called by agent_core before order execution.
    """

    def __init__(self):
        g = load_yaml_config("events_config.yaml")["guards"]
        self.earnings_block_days = int(g["earnings_block_days"])
        self.earnings_reduce_days = int(g["earnings_size_reduce_days"])
        self.rbi_block_sectors = set(g["rbi_block_sectors"])
        self.budget_block = bool(g["budget_block_all_new"])
        self.expiry_block_low = bool(g["expiry_block_low_conviction"])
        self.min_score_expiry = float(g["min_score_expiry"])

    def check(self, symbol: str, sector: str, score: float) -> dict:
        """
        Returns:
          {ok: bool, reason: str, size_multiplier: float}
        """
        ctx = event_flags.symbol_context(symbol, sector=sector)
        market_events = ctx.get("active_market_events") or []

        # Budget day → block all new
        if "budget" in market_events and self.budget_block:
            return {
                "ok": False,
                "reason": "Budget day: no new entries",
                "size_multiplier": 0.0,
            }

        # RBI day → block banks/NBFC/insurance sector
        if "rbi" in market_events and sector in self.rbi_block_sectors:
            return {
                "ok": False,
                "reason": f"RBI policy day: sector {sector} blocked",
                "size_multiplier": 0.0,
            }

        # FOMC → size half
        if "fomc" in market_events:
            return {
                "ok": True,
                "reason": "FOMC day: size reduced",
                "size_multiplier": 0.5,
            }

        # Expiry Thursday → block low conviction
        if (
            "expiry" in market_events
            and self.expiry_block_low
            and score < self.min_score_expiry
        ):
            return {
                "ok": False,
                "reason": f"Expiry Thu: score {score:.2f} < {self.min_score_expiry}",
                "size_multiplier": 0.0,
            }

        # Earnings proximity
        dte = ctx.get("days_to_earnings")
        if dte is not None:
            if dte <= self.earnings_block_days:
                return {
                    "ok": False,
                    "reason": f"Earnings in {dte}d: blocked",
                    "size_multiplier": 0.0,
                }
            if dte <= self.earnings_reduce_days:
                return {
                    "ok": True,
                    "reason": f"Earnings in {dte}d: size ×0.5",
                    "size_multiplier": 0.5,
                }

        # Corp action soon → size 0.7
        if ctx.get("has_corp_action_soon"):
            return {
                "ok": True,
                "reason": "Corp action soon: size ×0.7",
                "size_multiplier": 0.7,
            }

        return {"ok": True, "reason": "ok", "size_multiplier": 1.0}


event_guard = EventGuard()
