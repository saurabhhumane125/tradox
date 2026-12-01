import asyncio

from fastapi import WebSocket, WebSocketDisconnect

from app.core.logger import setup_logger
from app.news_engine.news_db import news_db

logger = setup_logger(__name__)


async def news_ws_handler(websocket: WebSocket):
    await websocket.accept()
    logger.info("News WS client connected")
    last_count = 0
    try:
        while True:
            recent = news_db.get_recent_processed(1)
            if len(recent) != last_count:
                new_items = recent[:5]
                await websocket.send_json({"type": "news_update", "data": new_items})
                last_count = len(recent)
            await asyncio.sleep(5)
    except WebSocketDisconnect:
        logger.info("News WS client disconnected")
    except Exception as e:
        logger.error(f"News WS error: {e}")
