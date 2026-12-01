from fastapi import APIRouter

from app.data_engine.pipeline.fii_dii_scheduler import fii_dii_scheduler
from app.data_engine.storage.fii_dii_store import fii_dii_store
from app.feature_engine.features.institutional_flow import institutional_flow

router = APIRouter()


@router.get("/latest")
async def latest():
    row = fii_dii_store.get_latest()
    return {"latest": row, "signal": institutional_flow.latest_signal()}


@router.get("/history")
async def history(days: int = 60):
    return {"days": days, "rows": fii_dii_store.get_history(days=days)}


@router.get("/features")
async def features(days: int = 60):
    df = institutional_flow.get_features_df(days=days)
    return {"rows": [] if df.empty else df.tail(days).to_dict(orient="records")}


@router.post("/fetch/now")
async def fetch_now():
    result = await fii_dii_scheduler.fetch_and_store()
    return {"ok": result is not None, "result": result}
