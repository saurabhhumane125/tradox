from app.agent.strategy.base_strategy import BaseStrategy


class BreakoutStrategy(BaseStrategy):
    name = "breakout"

    def evaluate(self, symbol, timeframe, features, prediction, regime) -> dict:
        regime_name = regime.get("regime", "")
        if regime_name != "LOW_VOL":
            return {
                "signal": "HOLD",
                "score": 0.0,
                "reason": "not low-vol setup",
                "atr": features.get("atr", 0),
            }

        close = float(features.get("close", 0))
        bb_upper = float(features.get("bb_upper", 0))
        bb_width = float(features.get("bb_width", 0))
        volume_ratio = float(features.get("volume_ratio", 1))
        atr = float(features.get("atr", 0))
        up = float(prediction["direction"].get("up", 0)) / 100

        # Squeeze + breakout up with volume surge
        if bb_width < 0.05 and close > bb_upper and volume_ratio > 1.5 and up >= 0.55:
            score = up * 0.4 + min(volume_ratio / 3, 0.3) + 0.2
            return {
                "signal": "BUY",
                "score": round(min(score, 1.0), 3),
                "reason": f"breakout up vol={volume_ratio:.1f}x",
                "atr": atr,
            }

        return {
            "signal": "HOLD",
            "score": 0.0,
            "reason": "no breakout entry",
            "atr": atr,
        }
