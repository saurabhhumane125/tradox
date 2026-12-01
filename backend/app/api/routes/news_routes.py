from fastapi import APIRouter, Query

from app.news_engine.news_db import news_db
from app.news_engine.services.sentiment_injector import sentiment_injector

router = APIRouter()


@router.get("/sentiment/{symbol}")
async def get_symbol_sentiment(symbol: str):
    data = news_db.get_symbol_sentiment(symbol.upper())
    return {"symbol": symbol.upper(), **data}


@router.get("/recent")
async def get_recent_news(hours: int = Query(default=24, le=72)):
    items = news_db.get_recent_processed(hours)
    return {
        "hours": hours,
        "count": len(items),
        "items": items[:50],
    }


@router.post("/inject")
async def inject_sentiment():
    from app.core.config import load_yaml_config

    timeframes = load_yaml_config("feature_config.yaml")["intervals"]["enabled"]
    count = sentiment_injector.inject_all(timeframes)
    return {"injected_pairs": count}


@router.get("/status")
async def news_status():
    recent = news_db.get_recent_processed(24)
    return {
        "articles_last_24h": len(recent),
        "sources": list({r["source"] for r in recent}),
    }
