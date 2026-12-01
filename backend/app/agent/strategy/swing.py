from app.agent.strategy.base_strategy import BaseStrategy


class SwingStrategy(BaseStrategy):
    """
    Multi-day hold strategy (3-15 days).
    ONLY evaluates on 'day' timeframe.
    Wider SL/target than intraday. Overnight risk accepted.
    Entry filter: trending regime + strong model conviction + healthy RSI.
    """

    name = "swing"

    def evaluate(self, symbol, timeframe, features, prediction, regime) -> dict:
        if timeframe != "day":
            return {
                "signal": "HOLD",
                "score": 0.0,
                "reason": "swing runs on day TF only",
                "atr": features.get("atr", 0),
            }

        regime_name = regime.get("regime", "")
        atr = float(features.get("atr", 0))
        close = float(features.get("close", 0))

        if regime_name not in ("TRENDING_UP", "TRENDING_DOWN"):
            return {
                "signal": "HOLD",
                "score": 0.0,
                "reason": f"swing needs trend (got {regime_name})",
                "atr": atr,
            }

        up = float(prediction["direction"].get("up", 0)) / 100
        down = float(prediction["direction"].get("down", 0)) / 100
        pred_return = float(prediction.get("predicted_return_pct", 0)) / 100
        rsi = float(features.get("rsi", 50))
        adx = float(regime.get("adx", 0))
        ema9 = float(features.get("ema_9", 0))
        ema21 = float(features.get("ema_21", 0))

        # Strong swing BUY setup
        if (
            regime_name == "TRENDING_UP"
            and up >= 0.60
            and pred_return >= 0.01  # min 1% expected move
            and 40 <= rsi <= 70  # not oversold, not overbought
            and adx >= 22  # trend strength
            and ema9 > ema21
            and close > ema9
        ):
            score = (
                up * 0.40
                + min(pred_return * 20, 0.25)
                + (adx / 100) * 0.20
                + regime.get("confidence", 0) * 0.15
            )
            return {
                "signal": "BUY",
                "score": round(min(score, 1.0), 3),
                "reason": (
                    f"swing-long trend={regime_name} up={up:.2f} "
                    f"ret={pred_return * 100:.2f}% rsi={rsi:.0f} adx={adx:.0f}"
                ),
                "atr": atr,
                "sl_mult": 3.0,  # wider SL for swing
                "tgt_mult": 6.0,  # wider target
                "hold_type": "swing",
            }

        return {"signal": "HOLD", "score": 0.0, "reason": "no swing setup", "atr": atr}


swing_strategy = SwingStrategy()
