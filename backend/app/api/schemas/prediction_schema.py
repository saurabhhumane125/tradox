from typing import Optional

from pydantic import BaseModel


class DirectionProbs(BaseModel):
    up: float
    sideways: float
    down: float


class PredictionResponse(BaseModel):
    symbol: str
    timeframe: str
    current_price: Optional[float]
    direction: DirectionProbs
    target_price: Optional[float]
    target_bullish: Optional[float]
    target_bearish: Optional[float]
    confidence_range: Optional[list[float]]
    signal: str
    entry_zone: Optional[list[float]]
    stop_loss: Optional[float]
    target1: Optional[float]
    target2: Optional[float]
    risk_reward: Optional[float]
    position_size_inr: Optional[float]
    quantity: Optional[int]
    entry_window: Optional[str]
    model_agreement: Optional[str]
    news_sentiment: Optional[float]
    confidence: Optional[float]
    regime: Optional[str]
    risk_level: Optional[str]
    predicted_at: Optional[str]
