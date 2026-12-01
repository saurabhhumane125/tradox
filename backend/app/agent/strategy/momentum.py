from app.agent.strategy.base_strategy import BaseStrategy


class MomentumStrategy(BaseStrategy):
    name = "momentum"

    def evaluate(self, symbol, timeframe, features, prediction, regime) -> dict:
        regime_name = regime.get("regime", "")
        if regime_name not in ("TRENDING_UP", "TRENDING_DOWN"):
            return {
                "signal": "HOLD",
                "score": 0.0,
                "reason": "no trend",
                "atr": features.get("atr", 0),
            }

        up = float(prediction["direction"].get("up", 0)) / 100
        down = float(prediction["direction"].get("down", 0)) / 100
        pred_return = float(prediction.get("predicted_return_pct", 0)) / 100
        atr = float(features.get("atr", 0))
        rsi = float(features.get("rsi", 50))

        # BUY: uptrend + model up + not overbought
        if regime_name == "TRENDING_UP" and up >= 0.55 and pred_return > 0 and rsi < 75:
            score = (
                up * 0.5 + min(pred_return * 5, 0.3) + regime.get("confidence", 0) * 0.2
            )
            return {
                "signal": "BUY",
                "score": round(min(score, 1.0), 3),
                "reason": f"momentum up (rsi={rsi:.0f}, ret={pred_return * 100:.2f}%)",
                "atr": atr,
            }

        # SELL (short) — currently disabled but return HOLD
        return {
            "signal": "HOLD",
            "score": 0.0,
            "reason": "no momentum entry",
            "atr": atr,
        }
