from abc import ABC, abstractmethod

from app.core.logger import setup_logger

logger = setup_logger(__name__)


class BaseStrategy(ABC):
    name: str = "base"

    @abstractmethod
    def evaluate(
        self,
        symbol: str,
        timeframe: str,
        features: dict,
        prediction: dict,
        regime: dict,
    ) -> dict:
        """
        Returns:
        {
          "signal": "BUY" | "SELL" | "HOLD",
          "score": 0.0-1.0,
          "reason": str,
          "atr": float,
        }
        """
        raise NotImplementedError
