# app/api/routes/prediction_routes.py

from fastapi import APIRouter, HTTPException, Query

from app.prediction_engine.aggregator import prediction_aggregator
from app.prediction_engine.prediction_store import prediction_store

router = APIRouter()


@router.get("/{symbol}")
async def get_prediction(
    symbol: str,
    timeframe: str = Query("day"),
):
    result = await prediction_aggregator.predict(symbol, timeframe)
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return result


@router.get("/{symbol}/history")
async def get_prediction_history(
    symbol: str,
    timeframe: str = Query("day"),
    limit: int = Query(50, ge=1, le=500),
):
    history = prediction_store.get_history(symbol, timeframe, limit)
    if not history:
        raise HTTPException(status_code=404, detail="No prediction history found")
    return {"symbol": symbol.upper(), "timeframe": timeframe, "history": history}


@router.get("/screener/signals")
async def screener(
    timeframe: str = Query("day"),
    signal: str = Query("BUY"),
):
    recent = prediction_store.get_recent_signals(limit=500)

    # 1. Filter by timeframe and signal
    filtered = [
        r
        for r in recent
        if r.get("timeframe") == timeframe
        and str(r.get("signal", "")).upper() == signal.upper()
    ]

    # 2. Deduplicate: keep only the latest prediction per symbol
    latest_by_symbol = {}
    for r in filtered:
        sym = r.get("symbol")
        if sym and sym not in latest_by_symbol:
            latest_by_symbol[sym] = r

    deduped = list(latest_by_symbol.values())

    # 3. Sort by confidence descending
    deduped.sort(key=lambda x: float(x.get("confidence") or 0), reverse=True)

    return {
        "timeframe": timeframe,
        "signal": signal.upper(),
        "count": len(deduped),
        "results": deduped,
    }


@router.get("/all/predict")
async def predict_all(timeframe: str = Query("day")):
    results = await prediction_aggregator.predict_all(timeframe)
    return {
        "timeframe": timeframe,
        "total": len(results),
        "predictions": results,
    }
