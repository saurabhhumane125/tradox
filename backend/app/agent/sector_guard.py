from app.agent.config import get_agent_config
from app.core.config import get_stocks_config
from app.paper_engine.portfolio import portfolio_manager


class SectorGuard:
    def __init__(self):
        stocks = get_stocks_config()["universe"]["stocks"]
        self.sector_map = {
            str(s["symbol"]).strip().upper(): str(s.get("sector", "UNKNOWN")).upper()
            for s in stocks
        }
        self.cfg = get_agent_config()

    def check(self, symbol: str) -> tuple[bool, str]:
        sec_cfg = self.cfg.sector()
        if not sec_cfg.get("enforce_no_duplicate_sector", True):
            return True, "OK"

        target_sector = self.sector_map.get(symbol.upper(), "UNKNOWN")
        max_per = int(sec_cfg.get("max_positions_per_sector", 1))

        positions = portfolio_manager.get_positions("agent")
        count = 0
        for p in positions:
            sec = self.sector_map.get(p["symbol"].upper(), "UNKNOWN")
            if sec == target_sector:
                count += 1

        if count >= max_per:
            return False, f"Sector cap reached ({target_sector}={count})"
        return True, "OK"


sector_guard = SectorGuard()
