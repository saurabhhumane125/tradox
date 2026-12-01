from fastapi import APIRouter, HTTPException, Query

from app.core.config import load_yaml_config
from app.data_engine.pipeline.universe_loader import universe_loader
from app.data_engine.storage.sqlite_handler import SQLiteHandler
from app.feature_engine.feature_store import feature_store
from app.news_engine.news_db import news_db

router = APIRouter()
db = SQLiteHandler()


@router.get("/universe")
async def get_universe():
    stocks = universe_loader.get_stock_list()
    return {"total": len(stocks), "stocks": stocks}


@router.get("/{symbol}/prediction")
async def get_stock_prediction(symbol: str, timeframe: str = Query("day")):
    from app.data_engine.services.market_price_service import market_price_service
    from app.prediction_engine.aggregator import prediction_aggregator

    result = await prediction_aggregator.predict(symbol, timeframe)
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])

    try:
        px = await market_price_service.get_display_price(symbol)
        # Keep model EOD economics; expose live display separately
        result["model_price"] = result.get("current_price")
        result["display_price"] = px.get("display_price") or result.get("current_price")
        result["price_source"] = px.get("price_source", "EOD")
        result["previous_close"] = px.get("previous_close")
        result["last_price"] = px.get("last_price")
        result["price_asof_date"] = px.get("asof_date")
        result["eod_price"] = px.get("eod_price")
        # Header-friendly: show LTP when auto/ltp succeeded
        if px.get("price_source") == "LTP" and px.get("display_price") is not None:
            result["current_price"] = px["display_price"]
        result["ltp_volume"] = px.get("volume")
    except Exception:
        result.setdefault("price_source", "EOD")
        result.setdefault("display_price", result.get("current_price"))
        result.setdefault("model_price", result.get("current_price"))

    return result


@router.get("/{symbol}/history")
async def get_stock_history(
    symbol: str, timeframe: str = Query("day"), days: int = Query(30)
):
    symbol = symbol.upper()
    if timeframe == "day":
        df = await db.get_daily_candles(symbol, days)
    else:
        df = await db.get_intraday_candles(symbol, timeframe, days)

    if df.is_empty():
        raise HTTPException(status_code=404, detail="No data found")

    return {"symbol": symbol, "timeframe": timeframe, "candles": df.to_dicts()}


@router.get("/{symbol}/news")
async def get_stock_news(symbol: str, hours: int = Query(24)):
    recent = news_db.get_recent_processed(hours)
    import json

    filtered = []
    for item in recent:
        syms = item.get("affected_symbols", "[]")
        try:
            sym_list = json.loads(syms) if isinstance(syms, str) else syms
        except Exception:
            sym_list = []
        if symbol.upper() in sym_list:
            filtered.append(item)

    return {
        "symbol": symbol.upper(),
        "hours": hours,
        "count": len(filtered),
        "items": filtered[:50],
    }


@router.get("/{symbol}/indicators")
async def get_stock_indicators(symbol: str, timeframe: str = Query("day")):
    df = feature_store.get_latest(symbol.upper(), timeframe, rows=1)
    if df.is_empty():
        raise HTTPException(status_code=404, detail="No indicators found")

    cfg = load_yaml_config("api_config.yaml")
    exclude = {"symbol", "timeframe", "ts", "warmup_ready"}
    row = df.to_dicts()[0]
    indicators = {k: v for k, v in row.items() if k not in exclude}
    return {"symbol": symbol.upper(), "timeframe": timeframe, "indicators": indicators}
