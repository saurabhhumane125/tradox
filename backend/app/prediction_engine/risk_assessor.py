# app/prediction_engine/risk_assessor.py

from app.core.config import load_yaml_config
from app.core.logger import setup_logger

logger = setup_logger(__name__)


class RiskAssessor:
    def __init__(self):
        cfg = load_yaml_config("prediction_config.yaml")
        risk_cfg = cfg["risk"]
        self.low_atr_max = float(risk_cfg["levels"]["low_atr_ratio_max"])
        self.high_atr_min = float(risk_cfg["levels"]["high_atr_ratio_min"])
        mkt_cfg = cfg["market"]
        self.min_breadth_bullish = float(mkt_cfg["min_breadth_bullish"])
        self.min_breadth_bearish = float(mkt_cfg["min_breadth_bearish"])

    def assess(self, features: dict, direction: str) -> dict:
        atr_ratio = float(features.get("atr_ratio") or 0.0)
        market_breadth = features.get("market_breadth")
        sector_breadth = features.get("sector_breadth")
        news_sentiment = float(features.get("news_sentiment_score") or 0.0)

        # Volatility level
        if atr_ratio <= self.low_atr_max:
            vol_level = "LOW"
        elif atr_ratio >= self.high_atr_min:
            vol_level = "HIGH"
        else:
            vol_level = "MODERATE"

        # Market alignment
        market_aligned = True
        if market_breadth is not None:
            if direction == "up" and float(market_breadth) < self.min_breadth_bullish:
                market_aligned = False
            elif (
                direction == "down" and float(market_breadth) > self.min_breadth_bearish
            ):
                market_aligned = False

        # Sector alignment
        sector_aligned = True
        if sector_breadth is not None:
            if direction == "up" and float(sector_breadth) < 0.5:
                sector_aligned = False
            elif direction == "down" and float(sector_breadth) > 0.5:
                sector_aligned = False

        # News alignment
        news_aligned = True
        if direction == "up" and news_sentiment < -0.2:
            news_aligned = False
        elif direction == "down" and news_sentiment > 0.2:
            news_aligned = False

        # Overall risk level
        risk_flags = sum(
            [
                vol_level == "HIGH",
                not market_aligned,
                not sector_aligned,
                not news_aligned,
            ]
        )

        if risk_flags == 0:
            risk_level = "LOW"
        elif risk_flags <= 2:
            risk_level = "MODERATE"
        else:
            risk_level = "HIGH"

        return {
            "risk_level": risk_level,
            "volatility_level": vol_level,
            "market_aligned": market_aligned,
            "sector_aligned": sector_aligned,
            "news_aligned": news_aligned,
            "atr_ratio": round(atr_ratio, 6),
            "market_breadth": market_breadth,
            "sector_breadth": sector_breadth,
        }


risk_assessor = RiskAssessor()
