# backend/app/api/routes/data_routes.py

import asyncio

from fastapi import APIRouter, HTTPException, WebSocket

from app.core.logger import setup_logger
from app.data_engine.pipeline.universe_loader import universe_loader
from app.data_engine.storage.memory_buffer import memory_buffer
from app.data_engine.storage.sqlite_handler import SQLiteHandler

logger = setup_logger(__name__)
router = APIRouter()
db = SQLiteHandler()


@router.get("/universe")
async def get_universe():
    """Get list of all tracked stocks."""
    stocks = universe_loader.get_stock_list()
    return {"total": len(stocks), "stocks": stocks}


@router.get("/daily/{symbol}")
async def get_daily_candles(symbol: str, days: int = 30):
    """Get historical daily candles for a stock."""
    symbol = symbol.upper()
    if not universe_loader.get_stock_info(symbol):
        raise HTTPException(status_code=404, detail=f"Symbol {symbol} not in universe")

    df = await db.get_daily_candles(symbol, days)
    if df.is_empty():
        raise HTTPException(status_code=404, detail=f"No daily data found for {symbol}")

    return {"symbol": symbol, "interval": "day", "candles": df.to_dicts()}


@router.get("/intraday/{symbol}")
async def get_intraday_candles(symbol: str, timeframe: str = "5minute", days: int = 5):
    """Get historical intraday candles."""
    symbol = symbol.upper()
    valid_timeframes = ["1minute", "5minute", "15minute", "30minute"]

    if timeframe not in valid_timeframes:
        raise HTTPException(
            status_code=400, detail=f"Invalid timeframe. Choose from {valid_timeframes}"
        )

    if not universe_loader.get_stock_info(symbol):
        raise HTTPException(status_code=404, detail=f"Symbol {symbol} not in universe")

    df = await db.get_intraday_candles(symbol, timeframe, days)
    if df.is_empty():
        raise HTTPException(
            status_code=404, detail=f"No intraday data found for {symbol} {timeframe}"
        )

    return {"symbol": symbol, "interval": timeframe, "candles": df.to_dicts()}


@router.get("/live/{symbol}")
async def get_live_candle(symbol: str, timeframe: str = "5minute"):
    """Get current live candle from memory buffer."""
    symbol = symbol.upper()
    current = memory_buffer.get_current_candle(symbol, timeframe)

    if not current:
        raise HTTPException(
            status_code=404,
            detail=f"No live data for {symbol}. "
            f"Market may be closed or WebSocket not connected.",
        )

    return {
        "symbol": symbol,
        "interval": timeframe,
        "candle": {
            "datetime": current.datetime,
            "open": current.open,
            "high": current.high,
            "low": current.low,
            "close": current.close,
            "volume": current.volume,
            "is_closed": current.is_closed,
        },
    }


@router.get("/buffer/status")
async def get_buffer_status():
    """Get status of in-memory buffers."""
    return {
        "buffer_stats": memory_buffer.get_buffer_stats(),
        "active_symbols": memory_buffer.get_all_symbols(),
    }


@router.websocket("/ws/prices")
async def websocket_prices(websocket: WebSocket):
    """Stream live price updates to frontend."""
    await websocket.accept()
    logger.info("Frontend WebSocket client connected")

    def price_update_handler(symbol, price, feed_data):
        return websocket.send_json(
            {
                "type": "price_update",
                "symbol": symbol,
                "price": price,
                "timestamp": feed_data.get("timestamp", ""),
            }
        )

    upstox_websocket_instance = None
    try:
        from app.data_engine.broker.upstox_websocket import upstox_websocket

        upstox_websocket_instance = upstox_websocket
        upstox_websocket.register_price_callback(price_update_handler)

        # Keep connection alive
        while True:
            await asyncio.sleep(1)
            await websocket.send_json({"type": "heartbeat"})

    except Exception as e:
        logger.error(f"WebSocket error: {e}")
    finally:
        logger.info("Frontend WebSocket client disconnected")
