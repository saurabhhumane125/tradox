import json
from pathlib import Path
from typing import Optional

from app.core.logger import setup_logger
from app.model_engine.utils.model_config import get_model_config

logger = setup_logger(__name__)


class ModelRegistry:
    def __init__(self):
        self.cfg = get_model_config()
        self.registry_path = Path(self.cfg.raw()["artifacts"]["registry_file"])
        self._registry: dict = {}
        self._load()

    def _load(self):
        if self.registry_path.exists():
            with open(self.registry_path, "r") as f:
                self._registry = json.load(f)
            logger.info(f"Registry loaded: {self.registry_path}")
        else:
            logger.warning("No registry found")

    def get_timeframe_entry(self, timeframe: str) -> Optional[dict]:
        return self._registry.get("timeframes", {}).get(timeframe)

    def get_classifier_path(self, timeframe: str) -> Optional[Path]:
        entry = self.get_timeframe_entry(timeframe)
        if not entry:
            return None
        p = Path(entry["classifier"])
        return p if p.exists() else None

    def get_regressor_path(self, timeframe: str) -> Optional[Path]:
        entry = self.get_timeframe_entry(timeframe)
        if not entry:
            return None
        p = Path(entry["regressor"])
        return p if p.exists() else None

    def get_features_path(self, timeframe: str) -> Optional[Path]:
        entry = self.get_timeframe_entry(timeframe)
        if not entry:
            return None
        p = Path(entry["features_file"])
        return p if p.exists() else None

    def get_available_timeframes(self) -> list[str]:
        return list(self._registry.get("timeframes", {}).keys())

    def get_metrics(self, timeframe: str) -> dict:
        entry = self.get_timeframe_entry(timeframe)
        if not entry:
            return {}
        return {
            "clf_metrics": entry.get("clf_metrics", {}),
            "reg_metrics": entry.get("reg_metrics", {}),
            "trained_at": entry.get("trained_at"),
            "rows_trained_on": entry.get("rows_trained_on"),
        }

    def status(self) -> dict:
        return {
            "registry_path": str(self.registry_path),
            "available_timeframes": self.get_available_timeframes(),
            "created_at": self._registry.get("created_at"),
        }

    def reload(self):
        self._registry = {}
        self._load()


model_registry = ModelRegistry()
