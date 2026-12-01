from fastapi import APIRouter, Body

from app.mlops.model_deployer import model_deployer
from app.mlops.retrain_scheduler import retrain_scheduler
from app.monitoring.alert_manager import alert_manager
from app.monitoring.data_quality import data_quality_monitor
from app.monitoring.drift_detector import drift_detector
from app.monitoring.model_monitor import model_monitor
from app.monitoring.prediction_accuracy import prediction_accuracy
from app.monitoring.retention import retention_manager
from app.monitoring.system_health import system_health

router = APIRouter()


@router.get("/health/latest")
async def health_latest(limit: int = 30):
    return {"snapshots": system_health.latest(limit=limit)}


@router.get("/health/snapshot")
async def health_snapshot():
    return system_health.snapshot()


@router.get("/data-quality/run")
async def dq_run():
    return data_quality_monitor.run_all()


@router.get("/data-quality/events")
async def dq_events(limit: int = 100):
    return {"events": data_quality_monitor.recent_events(limit=limit)}


@router.get("/alerts")
async def alerts(limit: int = 50):
    return {"alerts": alert_manager.recent(limit=limit)}


@router.post("/retention/run")
async def retention_run():
    return retention_manager.run_all()


@router.get("/model/accuracy")
async def model_accuracy(hours: int = 72):
    return prediction_accuracy.compute_all(hours=hours)


@router.get("/model/accuracy/{timeframe}")
async def model_accuracy_tf(timeframe: str, hours: int = 72):
    return prediction_accuracy.compute(timeframe, hours=hours)


@router.get("/model/drift")
async def model_drift(symbols_limit: int = 10):
    return drift_detector.check_all(symbols_limit=symbols_limit)


@router.get("/model/drift/{timeframe}")
async def model_drift_tf(timeframe: str, symbols_limit: int = 10):
    return drift_detector.check_timeframe(timeframe, symbols_limit=symbols_limit)


@router.get("/model/monitor/state")
async def model_monitor_state():
    return {
        "last_accuracy": model_monitor.last_accuracy,
        "last_drift": model_monitor.last_drift,
    }


@router.post("/retrain/run")
async def retrain_run(timeframes: list[str] | None = Body(default=None)):
    return retrain_scheduler.run_now(timeframes)


@router.post("/retrain/rollback/{timeframe}")
async def retrain_rollback(timeframe: str):
    return model_deployer.rollback(timeframe)


@router.get("/retrain/status")
async def retrain_status():
    return {
        "enabled": retrain_scheduler.enabled,
        "last_intraday": retrain_scheduler._last_intraday.isoformat()
        if retrain_scheduler._last_intraday
        else None,
        "last_swing": retrain_scheduler._last_swing.isoformat()
        if retrain_scheduler._last_swing
        else None,
        "drift_triggered_tfs": retrain_scheduler._drift_triggered_tfs(),
    }
