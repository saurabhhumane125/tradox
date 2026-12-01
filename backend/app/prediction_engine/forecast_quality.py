"""Describe forecast limitations without turning heuristic scores into probabilities."""
from datetime import datetime
import math
from zoneinfo import ZoneInfo


def forecast_quality(row: dict, base_prediction: dict, models: list[str]) -> dict:
    value = row.get("ts") or row.get("date") or row.get("datetime")
    as_of = str(value) if value is not None else None
    reasons = ["HORIZONS_HEURISTIC", "CONFIDENCE_UNCALIBRATED", "PROSPECTIVE_EDGE_UNVERIFIED"]
    try:
        stamp = datetime.fromisoformat(as_of.replace("Z", "+00:00"))
        now = datetime.now(ZoneInfo("Asia/Kolkata"))
        if stamp.tzinfo is not None:
            stamp = stamp.astimezone(now.tzinfo)
        age_days = (now.date() - stamp.date()).days
        # Conservative age check, not an exchange holiday/session calendar.
        if age_days < 0 or age_days > 4:
            reasons.append("FEATURE_DATE_REQUIRES_REVIEW")
    except (ValueError, TypeError, AttributeError):
        age_days = None
        reasons.append("FEATURE_DATE_UNKNOWN")
    try:
        price = float(row.get("close") or 0)
        valid_price = math.isfinite(price) and price > 0
    except (TypeError, ValueError):
        valid_price = False
    if not valid_price:
        reasons.append("INVALID_MODEL_PRICE")
    if base_prediction.get("error"):
        reasons.append("BASE_MODEL_UNAVAILABLE")
    if not any(m.startswith("GRU_") for m in models):
        reasons.append("GRU_UNAVAILABLE")
    return {
        "status": "RESEARCH_ONLY", "live_trading_validated": False,
        "feature_as_of": as_of, "feature_age_calendar_days": age_days,
        "forecast_method": "scaled_five_brain_heuristic_v1",
        "confidence_kind": "heuristic_score_not_probability",
        "horizon_unit": "calendar_days", "reasons": reasons,
    }
