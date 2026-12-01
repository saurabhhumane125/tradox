import asyncio

from fastapi import WebSocket, WebSocketDisconnect

from app.core.logger import setup_logger

logger = setup_logger(__name__)


async def agent_ws_handler(websocket: WebSocket):
    await websocket.accept()
    logger.info("Agent WS client connected")
    try:
        while True:
            await websocket.send_json(
                {"type": "agent_heartbeat", "status": "paper_mode", "data": {}}
            )
            await asyncio.sleep(5)
    except WebSocketDisconnect:
        logger.info("Agent WS disconnected")
    except Exception as e:
        logger.error(f"Agent WS error: {e}")
