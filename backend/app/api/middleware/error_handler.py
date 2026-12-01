from fastapi import Request
from fastapi.responses import JSONResponse

from app.core.logger import setup_logger

logger = setup_logger(__name__)


async def global_error_handler(request: Request, exc: Exception) -> JSONResponse:
    logger.error(f"Unhandled error: {request.url} | {exc}")
    return JSONResponse(
        status_code=500,
        content={
            "error": "internal_server_error",
            "detail": str(exc),
            "path": str(request.url),
        },
    )
