import asyncio
from datetime import datetime, timedelta

from app.core.config import load_yaml_config
from app.core.logger import setup_logger
from app.core.inference_executor import model_inference, training_work
from app.mlops.lgbm_retrainer import lgbm_retrainer
from app.mlops.model_deployer import model_deployer
from app.monitoring.alert_manager import alert_manager
from app.monitoring.model_monitor import model_monitor

logger = setup_logger(__name__)


class RetrainScheduler:
    def __init__(self):
        cfg = load_yaml_config("monitoring_config.yaml")["retrain"]
        self.enabled = bool(cfg["enabled"])
        self.intraday_days = int(cfg["intraday_cron_days"])
        self.swing_days = int(cfg["swing_cron_days"])
        self.on_drift = bool(cfg["on_drift_trigger"])
        self.tfs_local = cfg["timeframes_local"]
        self._task = None
        self._running = False
        self._last_intraday: datetime | None = None
        self._last_swing: datetime | None = None

    def _should_run_intraday(self) -> bool:
        if not self._last_intraday:
            return True
        return datetime.utcnow() - self._last_intraday >= timedelta(
            days=self.intraday_days
        )

    def _should_run_swing(self) -> bool:
        if not self._last_swing:
            return True
        return datetime.utcnow() - self._last_swing >= timedelta(days=self.swing_days)

    def _drift_triggered_tfs(self) -> list[str]:
        if not self.on_drift:
            return []
        state = model_monitor.last_drift or {}
        tfs = []
        for tf, r in state.items():
            if isinstance(r, dict) and r.get("consecutive_hits", 0) >= 3:
                tfs.append(tf)
        return tfs

    def run_now(self, timeframes: list[str] | None = None) -> dict:
        tfs = timeframes or self.tfs_local
        candidates = lgbm_retrainer.retrain(tfs)
        return self._promote_candidates(tfs, candidates)

    def _promote_candidates(self, tfs: list[str], candidates: dict) -> dict:
        promotions = {}
        for tf, cand in candidates.items():
            promotions[tf] = model_deployer.promote(tf, cand)
        alert_manager.emit(
            "info",
            "retrain",
            "Retrain cycle completed",
            f"tfs={tfs}",
            dedupe_key=None,
            meta={"promotions": promotions},
        )
        return {"candidates": candidates, "promotions": promotions}

    async def _loop(self):
        while self._running:
            try:
                drift_tfs = self._drift_triggered_tfs()
                intraday_tfs = [t for t in self.tfs_local if t != "day"]
                run_intraday = self._should_run_intraday()
                run_swing = self._should_run_swing()

                to_run: set[str] = set(drift_tfs)
                if run_intraday:
                    to_run.update(intraday_tfs)
                    self._last_intraday = datetime.utcnow()
                if run_swing:
                    to_run.add("day")
                    self._last_swing = datetime.utcnow()

                if to_run:
                    logger.info(f"Retrain triggered for {sorted(to_run)}")
                    tfs = sorted(to_run)
                    candidates = await training_work.run(lgbm_retrainer.retrain, tfs)
                    # Promotion clears/reloads the shared model cache; use the
                    # same serial lane as predictions to prevent concurrent reads.
                    await model_inference.run(self._promote_candidates, tfs, candidates)
            except Exception as e:
                logger.error(f"retrain_scheduler loop error: {e}")
            await asyncio.sleep(3600)  # check hourly

    def start(self):
        if not self.enabled or self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._loop())
        logger.info("RetrainScheduler started")

    def stop(self):
        self._running = False


retrain_scheduler = RetrainScheduler()
