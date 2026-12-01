from datetime import date, datetime

from app.core.config import load_yaml_config
from app.core.logger import setup_logger
from app.data_engine.storage.events_store import events_store

logger = setup_logger(__name__)


class EventFlags:
    """
    Provides per-symbol event-proximity flags for feature enrichment + agent guard.
    """

    def __init__(self):
        cfg = load_yaml_config("events_config.yaml")
        self.g = cfg["guards"]
        self.static = cfg["events"]["static"]

    @staticmethod
    def _is_thursday(d: date) -> bool:
        return d.weekday() == 3

    def _static_today(self) -> list[str]:
        today = date.today().isoformat()
        types = []
        if today in self.static.get("budget_dates", []):
            types.append("budget")
        if today in self.static.get("rbi_policy_dates", []):
            types.append("rbi")
        if today in self.static.get("fed_fomc_dates", []):
            types.append("fomc")
        if self._is_thursday(date.today()):
            types.append("expiry")
        return types

    def symbol_context(self, symbol: str, sector: str | None = None) -> dict:
        """
        Returns per-symbol event context including proximity + active market events.
        """
        upcoming = events_store.get_by_symbol(
            symbol, from_days=0, to_days=self.g["earnings_size_reduce_days"]
        )
        earnings_events = [e for e in upcoming if e.get("event_type") == "earnings"]
        div_events = [
            e for e in upcoming if e.get("event_type") in ("dividend", "split", "bonus")
        ]

        days_to_earnings = None
        if earnings_events:
            d0 = datetime.strptime(earnings_events[0]["event_date"], "%Y-%m-%d").date()
            days_to_earnings = (d0 - date.today()).days

        active_market = self._static_today()

        return {
            "symbol": symbol,
            "sector": sector,
            "days_to_earnings": days_to_earnings,
            "has_corp_action_soon": bool(div_events),
            "active_market_events": active_market,  # list e.g. ["expiry"], ["rbi","expiry"]
            "raw_upcoming": upcoming,
        }


event_flags = EventFlags()
