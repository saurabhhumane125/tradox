from app.agent.config import get_agent_config
from app.agent.storage import agent_storage
from app.core.logger import setup_logger
from app.paper_engine.order_manager import order_manager
from app.paper_engine.portfolio import portfolio_manager

logger = setup_logger(__name__)


class KillSwitch:
    KEY = "kill_switch"

    def __init__(self):
        self.cfg = get_agent_config()

    def is_active(self) -> bool:
        return agent_storage.get_state(self.KEY, "off") == "on"

    def activate(self, emergency_close: bool = False) -> dict:
        agent_storage.set_state(self.KEY, "on")
        logger.warning("KILL SWITCH ACTIVATED")

        closed = []
        if emergency_close or self.cfg.safety().get("kill_switch_emergency_close"):
            positions = portfolio_manager.get_positions("agent")
            for pos in positions:
                res = order_manager.close_position_market(
                    "agent", pos["symbol"], reason="kill_switch_close"
                )
                closed.append({"symbol": pos["symbol"], "result": res})
            logger.warning(f"Emergency close: {len(closed)} positions")

        return {"activated": True, "positions_closed": closed}

    def reset(self) -> dict:
        agent_storage.set_state(self.KEY, "off")
        logger.info("Kill switch reset")
        return {"activated": False}


kill_switch = KillSwitch()
