# backend/app/model_engine/utils/metrics.py

import math
from typing import Any, Optional

from sklearn.metrics import (
    accuracy_score,
    balanced_accuracy_score,
    f1_score,
    log_loss,
    mean_absolute_error,
    mean_squared_error,
    r2_score,
)


def classification_metrics(
    y_true: Any, y_pred: Any, y_proba: Optional[list] = None
) -> dict[str, Any]:
    out: dict[str, Any] = {
        "accuracy": float(accuracy_score(y_true, y_pred)),
        "balanced_accuracy": float(balanced_accuracy_score(y_true, y_pred)),
        "f1_macro": float(f1_score(y_true, y_pred, average="macro")),
    }

    if y_proba is not None:
        try:
            out["log_loss"] = float(log_loss(y_true, y_proba))
        except Exception:
            out["log_loss"] = None

    return out


def regression_metrics(y_true: Any, y_pred: Any) -> dict[str, float]:
    mse = float(mean_squared_error(y_true, y_pred))
    return {
        "mae": float(mean_absolute_error(y_true, y_pred)),
        "rmse": float(math.sqrt(mse)),
        "r2": float(r2_score(y_true, y_pred)),
        "directional_accuracy": float(
            sum(
                int((a >= 0 and b >= 0) or (a < 0 and b < 0))
                for a, b in zip(y_true, y_pred)
            )
            / max(1, len(y_true))
        ),
    }
