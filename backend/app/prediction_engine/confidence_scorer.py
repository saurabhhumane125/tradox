# app/prediction_engine/confidence_scorer.py

from app.core.logger import setup_logger

logger = setup_logger(__name__)


class ConfidenceScorer:
    def score(
        self,
        direction_probs: dict,
        news_sentiment: float,
        risk_assessment: dict,
        model_metrics: dict,
    ) -> float:
        up = float(direction_probs.get("up", 0.0))
        down = float(direction_probs.get("down", 0.0))
        sideways = float(direction_probs.get("sideways", 0.0))

        top_prob = max(up, down, sideways)

        # gap between top and second
        sorted_probs = sorted([up, down, sideways], reverse=True)
        prob_gap = sorted_probs[0] - sorted_probs[1]

        # model accuracy weight
        clf_acc = float((model_metrics.get("clf_metrics") or {}).get("accuracy", 0.5))

        # news alignment bonus
        news_bonus = abs(float(news_sentiment)) * 0.1

        # risk penalty
        risk_level = risk_assessment.get("risk_level", "MODERATE")
        risk_penalty = {"LOW": 0.0, "MODERATE": 0.05, "HIGH": 0.15}.get(
            risk_level, 0.05
        )

        confidence = (
            top_prob * 0.5 + prob_gap * 0.2 + clf_acc * 0.2 + news_bonus - risk_penalty
        )

        return round(min(max(confidence, 0.0), 1.0), 4)


confidence_scorer = ConfidenceScorer()
