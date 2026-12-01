import asyncio

from fastapi import WebSocket, WebSocketDisconnect

from app.core.logger import setup_logger
from app.data_engine.storage.memory_buffer import memory_buffer

logger = setup_logger(__name__)


async def price_ws_handler(websocket: WebSocket):
    await websocket.accept()
    logger.info("Price WS client connected")
    try:
        while True:
            stats = memory_buffer.get_buffer_stats()
            symbols = memory_buffer.get_all_symbols()
            prices = {}
            for sym in symbols:
                candle = memory_buffer.get_current_candle(sym, "1minute")
                if candle:
                    prices[sym] = {
                        "price": candle.close,
                        "volume": candle.volume,
                        "ts": candle.datetime,
                    }
            await websocket.send_json({"type": "price_update", "data": prices})
            await asyncio.sleep(1)
    except WebSocketDisconnect:
        logger.info("Price WS client disconnected")
    except Exception as e:
        logger.error(f"Price WS error: {e}")
