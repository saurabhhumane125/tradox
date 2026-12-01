import asyncio
import time
from typing import Optional

import httpx

from app.core.logger import setup_logger
from app.data_engine.broker.upstox_auth import upstox_auth
from app.live_engine.config import get_live_config

logger = setup_logger(__name__)


class UpstoxOrderClient:
    """Thin async client for Upstox order APIs with throttle + retry."""

    BASE = "https://api.upstox.com/v2"

    def __init__(self):
        self.cfg = get_live_config()
        self._call_times: list[float] = []

    async def _throttle(self):
        now = time.time()
        self._call_times = [t for t in self._call_times if now - t < 1.0]
        rps = self.cfg.rate_limit_rps()
        if len(self._call_times) >= rps:
            wait = 1.0 - (now - self._call_times[0])
            if wait > 0:
                await asyncio.sleep(wait)
        self._call_times.append(time.time())

    def _headers(self) -> dict:
        return upstox_auth.get_auth_headers()

    async def _request(
        self,
        method: str,
        path: str,
        json_body: Optional[dict] = None,
        params: Optional[dict] = None,
    ) -> dict:
        url = f"{self.BASE}{path}"
        timeout = self.cfg.request_timeout()
        retries = self.cfg.retry_count()
        delay = self.cfg.retry_delay()

        last_err = None
        for attempt in range(retries + 1):
            try:
                await self._throttle()
                async with httpx.AsyncClient(timeout=timeout) as client:
                    resp = await client.request(
                        method,
                        url,
                        headers=self._headers(),
                        json=json_body,
                        params=params,
                    )
                if resp.status_code == 401:
                    return {
                        "status": "error",
                        "error": "unauthorized",
                        "detail": "token invalid",
                    }
                resp.raise_for_status()
                return {"status": "ok", "data": resp.json()}

            except Exception as e:
                last_err = str(e)
                logger.warning(f"Upstox request failed ({attempt + 1}): {e}")
                if attempt < retries:
                    await asyncio.sleep(delay * (attempt + 1))

        return {"status": "error", "error": "request_failed", "detail": last_err}

    async def place_order(self, payload: dict) -> dict:
        return await self._request("POST", "/order/place", json_body=payload)

    async def modify_order(self, payload: dict) -> dict:
        return await self._request("PUT", "/order/modify", json_body=payload)

    async def cancel_order(self, order_id: str) -> dict:
        return await self._request(
            "DELETE", "/order/cancel", params={"order_id": order_id}
        )

    async def get_order_status(self, order_id: str) -> dict:
        return await self._request(
            "GET", "/order/details", params={"order_id": order_id}
        )

    async def get_positions(self) -> dict:
        return await self._request("GET", "/portfolio/short-term-positions")

    async def get_holdings(self) -> dict:
        return await self._request("GET", "/portfolio/long-term-holdings")

    async def get_order_book(self) -> dict:
        return await self._request("GET", "/order/retrieve-all")

    async def get_funds(self) -> dict:
        return await self._request("GET", "/user/get-funds-and-margin")


upstox_client = UpstoxOrderClient()
