# backend/app/main.py
import asyncio
import subprocess
import time as _time
from contextlib import asynccontextmanager
from datetime import datetime

import onnxruntime
import pytz
from fastapi import FastAPI, WebSocket
from fastapi.middleware.cors import CORSMiddleware

from app.agent.storage import agent_storage
from app.api.middleware.error_handler import global_error_handler
from app.api.middleware.rate_limiter import rate_limit_middleware
from app.api.session_market import router as session_market_router
from app.api.routes import (
    agent_routes,
    assistant_routes,
    auth_routes,
    backtest_routes,
    data_routes,
    events_routes,
    feature_routes,
    fii_dii_routes,
    live_routes,
    model_routes,
    monitoring_routes,
    multi_horizon_routes,
    news_routes,
    options_routes,
    paper_routes,
    prediction_routes,
    reports_routes,
    sector_routes,
    settings_routes,
    stocks,
)
from app.api.websocket.agent_ws import agent_ws_handler
from app.api.websocket.news_ws import news_ws_handler
from app.api.websocket.prediction_ws import prediction_ws_handler
from app.api.websocket.price_ws import price_ws_handler
from app.assistant.alerts_bus import alerts_bus
from app.assistant.rag_indexer import rag_indexer
from app.assistant.storage import assistant_storage
from app.assistant.copilot_api import router as copilot_router
from app.core.logger import setup_logger
from app.core.runtime_mode import is_dev, is_prod
from app.core.scheduler import scheduler
from app.data_engine.broker.upstox_auth import upstox_auth
from app.data_engine.broker.upstox_websocket import upstox_websocket
from app.data_engine.pipeline.events_scheduler import events_scheduler
from app.data_engine.pipeline.fii_dii_scheduler import fii_dii_scheduler
from app.data_engine.pipeline.options_scheduler import options_scheduler
from app.data_engine.pipeline.sector_scheduler import sector_scheduler
from app.data_engine.pipeline.universe_loader import universe_loader
from app.data_engine.storage.sqlite_handler import SQLiteHandler
from app.live_engine.failure_handler import failure_handler
from app.live_engine.position_sync import position_sync
from app.live_engine.storage import live_storage
from app.live_engine.token_manager import token_manager
from app.mlops.retrain_scheduler import retrain_scheduler
from app.model_engine.inference.model_loader import model_loader
from app.monitoring.data_quality import data_quality_monitor
from app.monitoring.model_monitor import model_monitor
from app.monitoring.storage import monitoring_storage
from app.monitoring.system_health import system_health
from app.news_engine.services.news_scheduler import news_scheduler
from app.news_engine.services.sentiment_injector import sentiment_injector
from app.paper_engine.position_tracker import position_tracker
from app.reports.reports_scheduler import reports_scheduler


def _ensure_ollama():
    import os

    import httpx

    try:
        r = httpx.get("http://127.0.0.1:11434/api/tags", timeout=2)
        if r.status_code == 200 and r.json().get("models"):
            return True
    except Exception:
        pass
    try:
        env = os.environ.copy()
        env["OLLAMA_MODELS"] = r"D:\Ollama\models"
        env["OLLAMA_HOME"] = r"D:\Ollama"
        subprocess.Popen(
            [r"D:\Ollama\App\ollama.exe", "serve"],
            creationflags=subprocess.CREATE_NO_WINDOW,
            env=env,
        )
        for _ in range(10):
            _time.sleep(1)
            try:
                r = httpx.get("http://127.0.0.1:11434/api/tags", timeout=2)
                if r.status_code == 200 and r.json().get("models"):
                    return True
            except Exception:
                continue
    except Exception as e:
        print(f"Ollama auto-start failed: {e}")
    return False


def get_live_config_enabled() -> bool:
    from app.live_engine.config import get_live_config

    return get_live_config().enabled()


logger = setup_logger(__name__)

IST = pytz.timezone("Asia/Kolkata")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # ── STARTUP ──────────────────────────────────────────
    logger.info("=" * 50)
    logger.info("TRADOX STARTUP")
    logger.info("=" * 50)

    _ensure_ollama()
    logger.info("Ollama check complete")

    # Step 1: Initialize database
    db = SQLiteHandler()
    db.init_db_sync()
    logger.info("Database ready")

    # Step 2: Preload models
    model_loader.preload_all()
    logger.info("Models preloaded")

    # Step 3: Load cached token
    token_loaded = upstox_auth.load_token_from_cache()
    if token_loaded:
        logger.info("Upstox token loaded from cache")
    else:
        logger.warning(
            "No valid Upstox token. Visit /auth/upstox/login to authenticate."
        )

    # Step 4: Load instrument universe
    if upstox_auth.is_token_valid():
        await universe_loader.load_instruments()
        symbols = universe_loader.get_symbols()
        logger.info(f"Universe loaded: {len(symbols)} stocks")
    else:
        logger.info("Skipping universe load until authenticated")

        # Step 4b: Background daily OHLC + feature refresh (fixes stale UI prices)
    if upstox_auth.is_token_valid():
        asyncio.create_task(
            scheduler.refresh_daily_market_data(reason="startup", rebuild_features=True)
        )
        logger.info("Startup market data refresh queued (background)")
    else:
        logger.warning("Startup refresh skipped — authenticate via /auth/upstox/login")

    # Step 5: WebSocket (production + market hours only)
    if is_prod() and upstox_auth.is_token_valid():
        now = datetime.now(IST)
        market_open = now.replace(hour=9, minute=15, second=0, microsecond=0)
        market_close = now.replace(hour=15, minute=30, second=0, microsecond=0)
        if market_open <= now <= market_close:
            instrument_keys = universe_loader.get_all_instrument_keys()
            asyncio.create_task(upstox_websocket.connect(instrument_keys))
            logger.info("WebSocket connection initiated")
        else:
            logger.info("Outside market hours, WebSocket skipped")
    else:
        logger.info("Dev mode: WebSocket skipped")

    # Step 6: Start scheduler
    await scheduler.start()
    logger.info("Scheduler started")

    # Step 7: Start news scheduler
    await news_scheduler.start()
    logger.info("News scheduler started")

    # Step 8: Start sentiment injector
    asyncio.create_task(sentiment_injector.inject_loop(interval_seconds=300))
    logger.info("Sentiment injector started")

    logger.info("TRADOX ready")
    logger.info(f"Mode: {'DEVELOPMENT' if is_dev() else 'PRODUCTION'}")
    logger.info("API docs: http://127.0.0.1:8000/docs")
    logger.info("=" * 50)
    # Step 9: Paper trading tracker
    asyncio.create_task(position_tracker.start_loop(interval_seconds=30))
    logger.info("Position tracker started")

    # Init agent DB
    agent_storage
    logger.info("Agent DB ready")

    # Live engine
    live_storage
    token_manager.start()
    if get_live_config_enabled():
        position_sync.start()
        asyncio.create_task(failure_handler.loop(60))
    logger.info("Live engine ready")

    # Monitoring (Phase 12A)
    monitoring_storage
    system_health.start()
    data_quality_monitor.start()
    logger.info("Monitoring loops started")

    model_monitor.start()
    logger.info("Model monitor loops started")

    retrain_scheduler.start()
    logger.info("Retrain scheduler started")

    fii_dii_scheduler.start()
    logger.info("FII/DII scheduler started")

    options_scheduler.start()
    logger.info("Options scheduler started")

    events_scheduler.start()
    sector_scheduler.start()
    logger.info("Events + Sector schedulers started")

    reports_scheduler.start()
    logger.info("Reports scheduler started")

    assistant_storage
    logger.info("Assistant ready")

    rag_indexer.start()
    logger.info("RAG indexer started")

    alerts_bus.start()
    logger.info("Assistant alerts bus started")

    logger.info(f"ONNX Runtime version: {onnxruntime.__version__}")

    yield

    # ── SHUTDOWN ─────────────────────────────────────────
    logger.info("TRADOX shutting down...")
    await scheduler.stop()
    await news_scheduler.stop()
    await upstox_websocket.disconnect()
    logger.info("Shutdown complete")
    position_tracker.stop()
    system_health.stop()
    data_quality_monitor.stop()
    model_monitor.stop()
    retrain_scheduler.stop()
    fii_dii_scheduler.stop()
    options_scheduler.stop()
    events_scheduler.stop()
    sector_scheduler.stop()
    reports_scheduler.stop()
    rag_indexer.stop()
    alerts_bus.stop()


def create_app() -> FastAPI:
    app = FastAPI(
        title="Tradox API",
        description="AI-powered Indian Stock Trading System",
        version="1.0.0",
        lifespan=lifespan,
        docs_url="/docs",
        redoc_url="/redoc",
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )
    app.middleware("http")(rate_limit_middleware)
    app.add_exception_handler(Exception, global_error_handler)

    app.include_router(auth_routes.router, prefix="/auth", tags=["Authentication"])
    app.include_router(data_routes.router, prefix="/data", tags=["Market Data"])
    app.include_router(feature_routes.router, prefix="/features", tags=["Features"])
    app.include_router(model_routes.router, prefix="/models", tags=["Models"])
    app.include_router(backtest_routes.router, prefix="/backtest", tags=["Backtest"])
    app.include_router(news_routes.router, prefix="/news", tags=["News"])
    app.include_router(
        prediction_routes.router, prefix="/prediction", tags=["Prediction"]
    )
    app.include_router(stocks.router, prefix="/stocks", tags=["Stocks"])
    app.include_router(session_market_router, prefix="/market", tags=["Market Data"])
    app.include_router(settings_routes.router, prefix="/settings", tags=["Settings"])
    app.include_router(paper_routes.router, prefix="/paper", tags=["Paper Trading"])
    app.include_router(agent_routes.router, prefix="/agent", tags=["Agent"])
    app.include_router(live_routes.router, prefix="/live", tags=["Live Trading"])
    app.include_router(
        monitoring_routes.router, prefix="/monitoring", tags=["Monitoring"]
    )
    app.include_router(fii_dii_routes.router, prefix="/fii-dii", tags=["FII/DII"])
    app.include_router(options_routes.router, prefix="/options", tags=["Options"])
    app.include_router(events_routes.router, prefix="/events", tags=["Events"])
    app.include_router(sector_routes.router, prefix="/sector", tags=["Sector"])
    app.include_router(reports_routes.router, prefix="/reports", tags=["Reports"])
    app.include_router(assistant_routes.router, prefix="/assistant", tags=["Assistant"])
    app.include_router(copilot_router, prefix="/assistant/copilot", tags=["Tradox Copilot"])
    app.include_router(
        multi_horizon_routes.router, prefix="/swing", tags=["Multi-Horizon Swing"]
    )

    @app.get("/health")
    async def health_check():
        from app.data_engine.storage.memory_buffer import memory_buffer

        return {
            "status": "running",
            "mode": "development" if is_dev() else "production",
            "authenticated": upstox_auth.is_token_valid(),
            "universe_size": len(universe_loader.get_symbols()),
            "buffer_stats": memory_buffer.get_buffer_stats(),
        }

    @app.websocket("/ws/prices")
    async def ws_prices(websocket: WebSocket):
        await price_ws_handler(websocket)

    @app.websocket("/ws/news")
    async def ws_news(websocket: WebSocket):
        await news_ws_handler(websocket)

    @app.websocket("/ws/predictions")
    async def ws_predictions(websocket: WebSocket):
        await prediction_ws_handler(websocket)

    @app.websocket("/ws/agent")
    async def ws_agent(websocket: WebSocket):
        await agent_ws_handler(websocket)

    return app


app = create_app()
