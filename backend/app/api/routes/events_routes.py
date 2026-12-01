from fastapi import APIRouter

from app.data_engine.pipeline.events_scheduler import events_scheduler
from app.data_engine.storage.events_store import events_store
from app.feature_engine.features.event_flags import event_flags

router = APIRouter()


@router.get("/upcoming")
async def upcoming(days: int = 30):
    return {"days": days, "events": events_store.get_upcoming(days=days)}


@router.get("/symbol/{symbol}")
async def by_symbol(symbol: str, from_days: int = -1, to_days: int = 15):
    return {
        "symbol": symbol.upper(),
        "events": events_store.get_by_symbol(
            symbol.upper(), from_days=from_days, to_days=to_days
        ),
    }


@router.get("/type/{event_type}")
async def by_type(event_type: str, days: int = 30):
    return {
        "type": event_type,
        "events": events_store.get_by_type(event_type, days=days),
    }


@router.get("/context/{symbol}")
async def context(symbol: str, sector: str = ""):
    return event_flags.symbol_context(symbol.upper(), sector=sector or "")


@router.post("/fetch/now")
async def fetch_now():
    return await events_scheduler.fetch_earnings_and_corp()
