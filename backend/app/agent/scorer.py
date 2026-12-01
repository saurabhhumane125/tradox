from app.agent.config import get_agent_config
from app.core.config import get_stocks_config
from app.data_engine.storage.options_store import options_store
from app.feature_engine.features.institutional_flow import institutional_flow
from app.feature_engine.features.options_flow import options_flow
from app.feature_engine.features.sector_rotation import sector_rotation


class OpportunityScorer:
    """
    Combines strategy score + timeframe weight + confidence + news + R:R + FII/DII flow.
    """

    def __init__(self):
        self.cfg = get_agent_config()
        stocks_cfg = get_stocks_config()["universe"]["stocks"]
        self._sector_map = {
            s["symbol"].strip().upper(): s.get("sector", "") for s in stocks_cfg
        }

    def _flow_bonus(self, signal: str) -> float:
        """FII/DII alignment bonus. Adds up to +0.15, subtracts up to -0.15."""
        try:
            s = institutional_flow.latest_signal()
            if not s.get("available"):
                return 0.0
            flow_sig = s.get("signal", "NEUTRAL")
            if signal == "BUY":
                if flow_sig == "STRONG_BULL":
                    return 0.15
                if flow_sig == "BULL":
                    return 0.08
                if flow_sig == "STRONG_BEAR":
                    return -0.15
                if flow_sig == "BEAR":
                    return -0.08
            elif signal == "SELL":
                if flow_sig == "STRONG_BEAR":
                    return 0.15
                if flow_sig == "BEAR":
                    return 0.08
                if flow_sig == "STRONG_BULL":
                    return -0.15
                if flow_sig == "BULL":
                    return -0.08
            return 0.0
        except Exception:
            return 0.0

    def score(
        self,
        strategy_result: dict,
        prediction: dict,
        timeframe: str,
        news_sentiment: float,
        atr: float,
        current_price: float,
    ) -> dict:
        base = float(strategy_result.get("score", 0))
        confidence = float(prediction.get("confidence", 0)) / 100
        tf_weight = self.cfg.timeframe_weight(timeframe)

        news_bonus = 0.0
        if strategy_result.get("signal") == "BUY" and news_sentiment > 0.1:
            news_bonus = min(news_sentiment, 0.3) * 0.5
        elif strategy_result.get("signal") == "SELL" and news_sentiment < -0.1:
            news_bonus = min(abs(news_sentiment), 0.3) * 0.5

        rr = float(prediction.get("risk_reward", 0))
        rr_bonus = min(rr / 3, 0.3) if rr > 0 else 0

        flow_bonus = self._flow_bonus(strategy_result.get("signal", ""))
        opt_bonus = self._options_bonus(
            prediction.get("symbol", ""), strategy_result.get("signal", "")
        )

        sector_bonus = self._sector_bonus(
            prediction.get("symbol", ""), strategy_result.get("signal", "")
        )

        final = (
            base * 0.28
            + confidence * 0.18
            + rr_bonus * 0.12
            + news_bonus * 0.08
            + (tf_weight / 5) * 0.08
            + flow_bonus * 0.10
            + opt_bonus * 0.08
            + sector_bonus * 0.08
        )

        return {
            "final_score": round(min(max(final, 0.0), 1.0), 3),
            "components": {
                "strategy": round(base, 3),
                "confidence": round(confidence, 3),
                "rr_bonus": round(rr_bonus, 3),
                "news_bonus": round(news_bonus, 3),
                "tf_weight": round(tf_weight / 5, 3),
                "flow_bonus": round(flow_bonus, 3),
                "opt_bonus": round(opt_bonus, 3),
                "sector_bonus": round(sector_bonus, 3),
            },
        }

    def _options_bonus(self, symbol: str, signal: str) -> float:
        """Options-based confluence bonus (-0.12 to +0.12)."""
        try:
            s = options_flow.latest_signal(symbol)
            if not s.get("available"):
                return 0.0
            snap = options_store.get_latest_snapshot(symbol)  # need import
            if not snap:
                return 0.0
            sig = (
                (snap.get("signal") or "NEUTRAL").upper()
                if isinstance(snap, dict)
                else ""
            )
            bull = {"BULLISH_PUT_WRITING", "PULL_UP_TO_MAXPAIN", "OVERSOLD_BULLISH"}
            bear = {
                "BEARISH_CALL_WRITING",
                "PULL_DOWN_TO_MAXPAIN",
                "OVERBOUGHT_BEARISH",
            }
            if signal == "BUY":
                if sig in bull:
                    return 0.12
                if sig in bear:
                    return -0.12
            if signal == "SELL":
                if sig in bear:
                    return 0.12
                if sig in bull:
                    return -0.12
            return 0.0
        except Exception:
            return 0.0

    def _sector_bonus(self, symbol: str, signal: str) -> float:
        try:
            sector = self._sector_map.get(symbol.upper(), "")
            if not sector:
                return 0.0
            score = sector_rotation.sector_score(sector)  # -1 to +1
            if signal == "BUY":
                return round(score * 0.10, 3)
            if signal == "SELL":
                return round(-score * 0.10, 3)
            return 0.0
        except Exception:
            return 0.0


opportunity_scorer = OpportunityScorer()
