from app.agent.strategy.base_strategy import BaseStrategy


class MeanReversionStrategy(BaseStrategy):
    name = "mean_reversion"

    def evaluate(self, symbol, timeframe, features, prediction, regime) -> dict:
        regime_name = regime.get("regime", "")
        if regime_name != "RANGING":
            return {
                "signal": "HOLD",
                "score": 0.0,
                "reason": "not ranging",
                "atr": features.get("atr", 0),
            }

        rsi = float(features.get("rsi", 50))
        bb_pct = float(features.get("bb_pct", 0.5))
        close = float(features.get("close", 0))
        bb_lower = float(features.get("bb_lower", 0))
        atr = float(features.get("atr", 0))
        up = float(prediction["direction"].get("up", 0)) / 100

        # BUY oversold near lower band
        if rsi < 30 and bb_pct < 0.2 and up >= 0.50:
            score = (0.3 - min(bb_pct, 0.3)) + (30 - rsi) / 100 + up * 0.3
            return {
                "signal": "BUY",
                "score": round(min(score, 1.0), 3),
                "reason": f"oversold rsi={rsi:.0f} bb={bb_pct:.2f}",
                "atr": atr,
            }

        return {
            "signal": "HOLD",
            "score": 0.0,
            "reason": "no mean-reversion entry",
            "atr": atr,
        }
