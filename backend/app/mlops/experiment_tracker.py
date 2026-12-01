from pathlib import Path

from app.core.config import load_yaml_config
from app.core.logger import setup_logger

logger = setup_logger(__name__)

try:
    import mlflow

    _MLFLOW_OK = True
except Exception:
    _MLFLOW_OK = False


class ExperimentTracker:
    def __init__(self):
        cfg = load_yaml_config("monitoring_config.yaml")["mlflow"]
        self.enabled = bool(cfg["enabled"]) and _MLFLOW_OK
        self.tracking_uri = cfg["tracking_uri"]
        self.experiment = cfg["experiment"]
        if self.enabled:
            Path("D:/tradox/mlflow").mkdir(parents=True, exist_ok=True)
            try:
                mlflow.set_tracking_uri(self.tracking_uri)
                mlflow.set_experiment(self.experiment)
            except Exception as e:
                logger.error(f"MLflow init failed, disabling: {e}")
                self.enabled = False

    def log_run(
        self,
        tf: str,
        params: dict,
        metrics: dict,
        artifact_paths: list[str] | None = None,
    ) -> str | None:
        if not self.enabled:
            return None
        try:
            with mlflow.start_run(run_name=f"{tf}_retrain") as run:
                mlflow.log_param("timeframe", tf)
                for k, v in params.items():
                    try:
                        mlflow.log_param(k, v)
                    except Exception:
                        pass
                for k, v in metrics.items():
                    try:
                        mlflow.log_metric(k, float(v))
                    except Exception:
                        pass
                for p in artifact_paths or []:
                    try:
                        if Path(p).exists():
                            mlflow.log_artifact(p)
                    except Exception:
                        pass

                return run.info.run_id if run else None
        except Exception as e:
            logger.error(f"MLflow log_run failed: {e}")
            return None


experiment_tracker = ExperimentTracker()
