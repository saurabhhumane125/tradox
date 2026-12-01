from fastapi import APIRouter, HTTPException, Query

from app.feature_engine.feature_store import feature_store
from app.feature_engine.services.live_feature_service import live_feature_service

router = APIRouter()


@router.get("/status")
async def feature_status():
    return feature_store.status()


@router.get("/{symbol}")
async def get_features(
    symbol: str,
    timeframe: str = Query("day"),
    rows: int = Query(100, ge=1, le=1000),
):
    df = feature_store.load_historical(symbol, timeframe)
    if df.is_empty():
        df = feature_store.get_latest(symbol, timeframe, rows=rows)

    if df.is_empty():
        raise HTTPException(status_code=404, detail="features not found")

    return {
        "symbol": symbol.upper(),
        "timeframe": timeframe,
        "rows": min(rows, df.height),
        "data": df.tail(rows).to_dicts(),
    }


@router.get("/{symbol}/latest")
async def get_latest_feature(symbol: str, timeframe: str = Query("day")):
    df = feature_store.get_latest(symbol, timeframe, rows=1)
    if df.is_empty():
        raise HTTPException(status_code=404, detail="latest feature not found")

    return {
        "symbol": symbol.upper(),
        "timeframe": timeframe,
        "data": df.to_dicts()[0],
    }


@router.post("/build/{symbol}")
async def build_features(symbol: str, timeframe: str = Query("day")):
    return await live_feature_service.build_historical(symbol, timeframe)


@router.post("/live/{symbol}")
async def build_live_features(symbol: str, timeframe: str = Query("5minute")):
    return await live_feature_service.build_live(symbol, timeframe)
