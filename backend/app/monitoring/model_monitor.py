import asyncio

from app.core.config import load_yaml_config
from app.core.logger import setup_logger
from app.core.inference_executor import maintenance_work
from app.monitoring.drift_detector import drift_detector
from app.monitoring.prediction_accuracy import prediction_accuracy

logger = setup_logger(__name__)


class ModelMonitor:
    def __init__(self):
        mm = load_yaml_config("monitoring_config.yaml")["model_monitor"]
        dr = load_yaml_config("monitoring_config.yaml")["drift"]
        self.acc_interval = int(mm["interval_seconds"])
        self.drift_interval = int(dr["interval_seconds"])
        self._acc_task = None
        self._drift_task = None
        self._running = False
        self.last_accuracy: dict = {}
        self.last_drift: dict = {}

    async def _accuracy_loop(self):
        while self._running:
            try:
                self.last_accuracy = await maintenance_work.run(prediction_accuracy.compute_all, hours=72)
            except Exception as e:
                logger.error(f"accuracy loop error: {e}")
            await asyncio.sleep(self.acc_interval)

    async def _drift_loop(self):
        while self._running:
            try:
                self.last_drift = await maintenance_work.run(drift_detector.check_all, symbols_limit=10)
            except Exception as e:
                logger.error(f"drift loop error: {e}")
            await asyncio.sleep(self.drift_interval)

    def start(self):
        if self._running:
            return
        self._running = True
        self._acc_task = asyncio.create_task(self._accuracy_loop())
        self._drift_task = asyncio.create_task(self._drift_loop())
        logger.info("ModelMonitor loops started")

    def stop(self):
        self._running = False


model_monitor = ModelMonitor()
