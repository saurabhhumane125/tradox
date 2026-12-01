# backend/app/model_engine/inference/predictor.py

from typing import Any, Optional

import numpy as np

from app.core.config import get_stocks_config, load_yaml_config
from app.core.logger import setup_logger
from app.feature_engine.feature_store import feature_store
from app.model_engine.inference.model_loader import model_loader
from app.model_engine.registry.model_registry import model_registry

logger = setup_logger(__name__)

DROP_ALWAYS = {
    "target_end_ts",
    "symbol",
    "timeframe",
    "ts",
    "date",
    "datetime",
    "future_close",
    "target_return",
    "target_direction",
    "target_horizon_bars",
    "sector",
    "market_cap",
    "warmup_ready",
}

LABEL_MAP = {0: "down", 1: "sideways", 2: "up"}


class Predictor:
    def __init__(self):
        self.cfg = load_yaml_config("model_config.yaml")

    def _get_feature_row(self, row: dict, expected: list[str]) -> np.ndarray:
        feature_row = []
        for col in expected:
            val = row.get(col, 0.0)
            try:
                fval = float(val)
                if np.isnan(fval) or np.isinf(fval):
                    fval = 0.0
            except Exception:
                fval = 0.0
            feature_row.append(fval)
        return np.ascontiguousarray(np.array([feature_row], dtype=np.float64))

    def predict(self, symbol: str, timeframe: str) -> dict[str, Any]:
        symbol = symbol.strip().upper()

        available = model_registry.get_available_timeframes()
        if timeframe not in available:
            return {
                "symbol": symbol,
                "timeframe": timeframe,
                "error": f"No model for timeframe {timeframe}",
                "available_timeframes": available,
            }

        clf: Any = model_loader.load_classifier(timeframe)
        reg: Any = model_loader.load_regressor(timeframe)
        features: Optional[list[str]] = model_loader.load_features(timeframe)

        if clf is None or reg is None or not features:
            return {
                "symbol": symbol,
                "timeframe": timeframe,
                "error": "Model files missing or not loaded",
            }

        df = feature_store.get_latest(symbol, timeframe, rows=1)
        if df.is_empty():
            return {
                "symbol": symbol,
                "timeframe": timeframe,
                "error": "No live features available",
            }

        row = df.to_dicts()[0]
        expected = [f for f in features if f not in DROP_ALWAYS]

        X = self._get_feature_row(row, expected)

        if X.shape[1] == 0:
            return {
                "symbol": symbol,
                "timeframe": timeframe,
                "error": "Feature row is empty",
            }

        logger.debug(f"Predict | {symbol} {timeframe} | X={X.shape}")

        # Classification
        try:
            dir_proba = clf.predict_proba(X)[0].tolist()
            dir_pred = int(np.argmax(dir_proba))
            dir_label = LABEL_MAP.get(dir_pred, "unknown")
        except Exception as e:
            logger.error(f"Classifier failed {symbol} {timeframe}: {e}")
            return {
                "symbol": symbol,
                "timeframe": timeframe,
                "error": f"Classifier error: {str(e)}",
            }

        # Regression
        try:
            ret_pred = float(reg.predict(X)[0])
        except Exception as e:
            logger.error(f"Regressor failed {symbol} {timeframe}: {e}")
            ret_pred = 0.0

        current_close = float(row.get("close", 0.0))
        target_price = (
            round(current_close * (1 + ret_pred), 2) if current_close else None
        )

        return {
            "symbol": symbol,
            "timeframe": timeframe,
            "direction": dir_label,
            "direction_probabilities": {
                "down": round(dir_proba[0], 4) if len(dir_proba) > 0 else 0.0,
                "sideways": round(dir_proba[1], 4) if len(dir_proba) > 1 else 0.0,
                "up": round(dir_proba[2], 4) if len(dir_proba) > 2 else 0.0,
            },
            "predicted_return_pct": round(ret_pred * 100, 4),
            "current_price": current_close,
            "target_price": target_price,
            "features_used": len(expected),
        }

    def predict_all(self, timeframe: str) -> list[dict[str, Any]]:
        symbols = [
            str(s["symbol"]).strip().upper()
            for s in get_stocks_config()["universe"]["stocks"]
        ]
        return [self.predict(sym, timeframe) for sym in symbols]


predictor = Predictor()
