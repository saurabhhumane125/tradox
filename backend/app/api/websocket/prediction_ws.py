import asyncio

from fastapi import WebSocket, WebSocketDisconnect

from app.core.logger import setup_logger
from app.prediction_engine.prediction_store import prediction_store

logger = setup_logger(__name__)


async def prediction_ws_handler(websocket: WebSocket):
    await websocket.accept()
    logger.info("Prediction WS client connected")
    try:
        while True:
            signals = prediction_store.get_recent_signals(limit=20)
            await websocket.send_json({"type": "prediction_update", "data": signals})
            await asyncio.sleep(10)
    except WebSocketDisconnect:
        logger.info("Prediction WS disconnected")
    except Exception as e:
        logger.error(f"Prediction WS error: {e}")
