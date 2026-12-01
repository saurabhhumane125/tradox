from fastapi import APIRouter

from app.data_engine.pipeline.sector_scheduler import sector_scheduler
from app.data_engine.storage.sector_store import sector_store
from app.feature_engine.features.sector_rotation import sector_rotation

router = APIRouter()


@router.get("/latest")
async def latest():
    return {
        "sectors": sector_store.get_latest(),
        "top_bottom": sector_rotation.top_bottom(),
    }


@router.get("/history/{sector}")
async def history(sector: str, days: int = 60):
    return {"sector": sector, "rows": sector_store.get_history(sector, days=days)}


@router.get("/score/{sector}")
async def score(sector: str):
    return {"sector": sector, "score": sector_rotation.sector_score(sector)}


@router.post("/fetch/now")
async def fetch_now():
    return {"updated": await sector_scheduler.fetch_once()}
