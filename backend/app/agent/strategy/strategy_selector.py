from app.agent.strategy.breakout import BreakoutStrategy
from app.agent.strategy.mean_reversion import MeanReversionStrategy
from app.agent.strategy.momentum import MomentumStrategy
from app.agent.strategy.swing import SwingStrategy


class StrategySelector:
    """
    Regime + timeframe aware strategy selection.
    Swing strategy is TF-aware: only day TF picks it up.
    """

    def __init__(self):
        self.strategies = {
            "momentum": MomentumStrategy(),
            "mean_reversion": MeanReversionStrategy(),
            "breakout": BreakoutStrategy(),
            "swing": SwingStrategy(),
        }

    def select(self, regime_name: str, timeframe: str = None):
        mapping = {
            "TRENDING_UP": ["momentum"],
            "TRENDING_DOWN": ["momentum"],
            "RANGING": ["mean_reversion"],
            "LOW_VOL": ["breakout"],
            "HIGH_VOL": [],
            "MIXED": ["momentum", "mean_reversion"],
            "UNKNOWN": [],
        }
        keys = mapping.get(regime_name, [])

        # Add swing on daily trending regimes
        if timeframe == "day" and regime_name in ("TRENDING_UP", "TRENDING_DOWN"):
            keys.append("swing")

        return [self.strategies[k] for k in keys if k in self.strategies]


strategy_selector = StrategySelector()
