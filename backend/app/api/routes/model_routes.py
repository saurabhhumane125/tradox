from fastapi import APIRouter, HTTPException, Query

from app.model_engine.inference.model_loader import model_loader
from app.model_engine.inference.predictor import predictor
from app.model_engine.registry.model_registry import model_registry

router = APIRouter()


@router.get("/status")
async def model_status():
    return model_registry.status()


@router.get("/metrics/{timeframe}")
async def model_metrics(timeframe: str):
    metrics = model_registry.get_metrics(timeframe)
    if not metrics:
        raise HTTPException(status_code=404, detail=f"No metrics for {timeframe}")
    return metrics


@router.get("/predict/{symbol}")
async def predict(
    symbol: str,
    timeframe: str = Query("day"),
):
    result = predictor.predict(symbol, timeframe)
    if "error" in result:
        raise HTTPException(status_code=400, detail=result["error"])
    return result


@router.get("/predict-all")
async def predict_all(timeframe: str = Query("day")):
    return predictor.predict_all(timeframe)


@router.post("/reload")
async def reload_models():
    from app.model_engine.registry.model_registry import model_registry

    model_registry.reload()
    model_loader.clear_cache()
    model_loader.preload_all()
    return {
        "status": "reloaded",
        "timeframes": model_registry.get_available_timeframes(),
    }
