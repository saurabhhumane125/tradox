from fastapi import APIRouter, HTTPException

from app.data_engine.storage.options_store import options_store
from app.feature_engine.features.options_flow import options_flow

router = APIRouter()


@router.get("/latest/{symbol}")
async def latest(symbol: str):
    s = symbol.upper()
    snap = options_store.get_latest_snapshot(s)
    if not snap:
        raise HTTPException(404, "No snapshot")
    return snap


@router.get("/daily/{symbol}")
async def daily(symbol: str, days: int = 60):
    return {
        "symbol": symbol.upper(),
        "rows": options_store.get_daily_history(symbol.upper(), days=days),
    }


@router.get("/all-latest")
async def all_latest():
    return {"rows": options_store.get_all_latest_daily()}


@router.get("/signal/{symbol}")
async def signal(symbol: str):
    return options_flow.latest_signal(symbol.upper())


@router.post("/fetch/{symbol}")
async def fetch_now(symbol: str, kind: str = "stock"):
    row = options_flow.fetch_and_store(symbol.upper(), kind=kind)
    return {"ok": row is not None, "result": row}
