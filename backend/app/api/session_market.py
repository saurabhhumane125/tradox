from typing import Literal

from fastapi import APIRouter, HTTPException

from app.data_engine.services.session_market_service import session_market_service

router = APIRouter()


@router.get("/session/{symbol}")
async def session_snapshot(symbol: str, timeframe: Literal["day", "1minute", "5minute", "15minute", "30minute"] = "day"):
    try:
        return await session_market_service.snapshot(symbol, timeframe)
    except PermissionError as exc:
        raise HTTPException(status_code=401, detail=str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
