import json
from typing import Optional

import joblib

from app.core.logger import setup_logger
from app.model_engine.registry.model_registry import model_registry

logger = setup_logger(__name__)


class ModelLoader:
    def __init__(self):
        self._clf_cache: dict = {}
        self._reg_cache: dict = {}
        self._features_cache: dict[str, list[str]] = {}

    def load_classifier(self, timeframe: str) -> Optional[object]:
        if timeframe in self._clf_cache:
            return self._clf_cache[timeframe]
        path = model_registry.get_classifier_path(timeframe)
        if not path:
            logger.warning(f"Classifier not found: {timeframe}")
            return None
        model = joblib.load(path)
        self._clf_cache[timeframe] = model
        logger.info(f"Classifier loaded: {timeframe}")
        return model

    def load_regressor(self, timeframe: str) -> Optional[object]:
        if timeframe in self._reg_cache:
            return self._reg_cache[timeframe]
        path = model_registry.get_regressor_path(timeframe)
        if not path:
            logger.warning(f"Regressor not found: {timeframe}")
            return None
        model = joblib.load(path)
        self._reg_cache[timeframe] = model
        logger.info(f"Regressor loaded: {timeframe}")
        return model

    def load_features(self, timeframe: str) -> list[str]:
        if timeframe in self._features_cache:
            return self._features_cache[timeframe]
        path = model_registry.get_features_path(timeframe)
        if not path:
            logger.warning(f"Features file not found: {timeframe}")
            return []
        with open(path, "r") as f:
            data = json.load(f)
        features = data.get("features", [])
        self._features_cache[timeframe] = features
        logger.info(f"Features loaded: {timeframe} ({len(features)} cols)")
        return features

    def preload_all(self):
        for tf in model_registry.get_available_timeframes():
            self.load_classifier(tf)
            self.load_regressor(tf)
            self.load_features(tf)
        logger.info("All models preloaded")

    def clear_cache(self):
        self._clf_cache.clear()
        self._reg_cache.clear()
        self._features_cache.clear()


model_loader = ModelLoader()
