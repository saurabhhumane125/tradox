import asyncio

from app.core.logger import setup_logger
from app.data_engine.broker.upstox_auth import upstox_auth
from app.live_engine.position_sync import position_sync
from app.live_engine.upstox_client import upstox_client

logger = setup_logger(__name__)


class FailureHandler:
    """
    Handles broker connectivity loss:
    - Detects failure via health probe
    - Re-verifies auth
    - Triggers immediate resync when back online
    """

    def __init__(self):
        self._healthy = True

    async def probe(self) -> bool:
        if not upstox_auth.is_token_valid():
            self._healthy = False
            return False
        res = await upstox_client.get_funds()
        healthy = res.get("status") == "ok"

        if not self._healthy and healthy:
            logger.warning("Broker back online — running full resync")
            await position_sync.sync_positions()
            await position_sync.sync_orders()

        self._healthy = healthy
        return healthy

    async def loop(self, interval: int = 60):
        while True:
            try:
                await self.probe()
            except Exception as e:
                logger.error(f"failure_handler probe error: {e}")
            await asyncio.sleep(interval)


failure_handler = FailureHandler()
