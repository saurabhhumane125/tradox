import asyncio
from datetime import datetime, time

import pytz

from app.core.logger import setup_logger
from app.data_engine.broker.upstox_auth import upstox_auth
from app.live_engine.config import get_live_config

logger = setup_logger(__name__)


class TokenManager:
    """
    Ensures Upstox token is valid every trading day.
    Since Upstox uses OAuth login redirect, we cannot silently refresh — we can
    only detect + alert. This module owns validity checks + daily reminder job.
    """

    def __init__(self):
        self.cfg = get_live_config()
        self._running = False

    def is_valid(self) -> bool:
        return upstox_auth.is_token_valid()

    def status(self) -> dict:
        return {
            "valid": self.is_valid(),
            "auth_url": upstox_auth.get_login_url() if not self.is_valid() else None,
        }

    def _parse_time(self, s: str) -> time:
        h, m = map(int, s.split(":"))
        return time(h, m)

    async def _daily_loop(self):
        ist = pytz.timezone("Asia/Kolkata")
        refresh_t = self._parse_time(self.cfg.token_refresh_time())
        logger.info(f"Token daily check loop started (target {refresh_t})")

        while self._running:
            now = datetime.now(ist)
            if (
                now.time().hour == refresh_t.hour
                and now.time().minute == refresh_t.minute
            ):
                if not self.is_valid():
                    logger.error(
                        "UPSTOX TOKEN INVALID — manual re-auth required "
                        "at /auth/upstox/login"
                    )
                else:
                    logger.info("Upstox token verified for today")
                await asyncio.sleep(60)
            await asyncio.sleep(20)

    def start(self):
        if self._running:
            return
        self._running = True
        asyncio.create_task(self._daily_loop())
        logger.info("Token manager started")

    def stop(self):
        self._running = False


token_manager = TokenManager()
