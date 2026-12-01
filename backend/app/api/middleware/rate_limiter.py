import time
from collections import defaultdict, deque

from fastapi import Request
from fastapi.responses import JSONResponse

from app.core.config import load_yaml_config
from app.core.logger import setup_logger

logger = setup_logger(__name__)

cfg = load_yaml_config("api_config.yaml")
RATE_LIMITS = cfg.get("rate_limits", {})


class RateLimiter:
    def __init__(self):
        self._calls: dict[str, deque] = defaultdict(deque)

    def is_allowed(self, key: str, limit: int, window: int) -> bool:
        now = time.time()
        calls = self._calls[key]
        while calls and now - calls[0] > window:
            calls.popleft()
        if len(calls) >= limit:
            return False
        calls.append(now)
        return True


rate_limiter = RateLimiter()

HEAVY_PREFIXES = ["/prediction", "/models", "/backtest"]


async def rate_limit_middleware(request: Request, call_next):
    path = request.url.path
    is_heavy = any(path.startswith(p) for p in HEAVY_PREFIXES)

    if is_heavy:
        key = f"heavy:{request.client.host}"
        limit = int(RATE_LIMITS.get("heavy_rpm", 30))
        if not rate_limiter.is_allowed(key, limit, 60):
            logger.warning(f"Rate limited: {path}")
            return JSONResponse(
                status_code=429,
                content={"error": "rate_limit_exceeded", "retry_after": 60},
            )

    return await call_next(request)
