from pathlib import Path

from fastapi import APIRouter
from fastapi.responses import FileResponse

from app.prediction_engine.multi_horizon_generator import multi_horizon_generator
from app.prediction_engine.prediction_auditor import prediction_auditor

router = APIRouter()


@router.get("/forecast/{symbol}")
async def get_multi_horizon_forecast(symbol: str, log_audit: bool = True):
    return await multi_horizon_generator.generate_symbol_forecasts(
        symbol, log_to_audit=log_audit
    )


@router.get("/audit/summary")
async def get_audit_summary():
    return {"accuracy_stats": prediction_auditor.get_audit_summary()}


@router.get("/audit/pivoted")
async def get_pivoted_audit(limit: int = 50):
    return {"forecasts": prediction_auditor.get_pivoted_forecasts(limit=limit)}


@router.get("/audit/export-csv")
async def export_audit_csv():
    path_str = prediction_auditor.export_pivoted_csv()
    p = Path(path_str)
    if not p.exists():
        return {"error": "CSV not generated yet"}
    return FileResponse(
        path=str(p), media_type="text/csv", filename="multi_horizon_audit_pivoted.csv"
    )
