# app/prediction_engine/aggregator.py

from datetime import datetime

import pytz

from app.core.config import load_yaml_config
from app.core.inference_executor import model_inference
from app.core.logger import setup_logger
from app.feature_engine.feature_store import feature_store
from app.model_engine.inference.predictor import predictor
from app.model_engine.registry.model_registry import model_registry
from app.news_engine.news_db import news_db
from app.prediction_engine.confidence_scorer import confidence_scorer
from app.prediction_engine.prediction_store import prediction_store
from app.prediction_engine.price_target import price_target_calculator
from app.prediction_engine.profit_filter import profit_filter
from app.prediction_engine.risk_assessor import risk_assessor
from app.prediction_engine.signal_generator import signal_generator

logger = setup_logger(__name__)

IST = pytz.timezone("Asia/Kolkata")


class PredictionAggregator:
    def __init__(self):
        cfg = load_yaml_config("prediction_config.yaml")
        self.timing_cfg = cfg["timing"]
        bt_cfg = load_yaml_config("backtest_config.yaml")
        self.initial_cash = float(bt_cfg["capital"]["initial_cash"])
        self.risk_pct = float(bt_cfg["risk"]["risk_per_trade_pct"])
        self.max_pos_pct = float(bt_cfg["risk"]["max_position_pct"])

    def _detect_regime(self, features: dict) -> str:
        adx = features.get("adx")
        cfg = load_yaml_config("prediction_config.yaml")["regime"]
        adx_trend = float(cfg["adx_trending_min"])
        adx_range = float(cfg["adx_ranging_max"])

        if adx is None:
            return "UNKNOWN"
        adx = float(adx)
        if adx >= adx_trend:
            return "TRENDING"
        elif adx <= adx_range:
            return "RANGING"
        return "MIXED"

    def _entry_window(self, timeframe: str) -> str:
        now = datetime.now(IST)
        cutoff_str = self.timing_cfg["intraday_cutoff_time"]
        cutoff_h, cutoff_m = map(int, cutoff_str.split(":"))
        cutoff = now.replace(hour=cutoff_h, minute=cutoff_m, second=0)
        mins = int(self.timing_cfg["entry_window_minutes"])

        if timeframe == "day":
            days = int(self.timing_cfg["swing_hold_days_default"])
            return f"swing: hold {days} days"

        if now >= cutoff:
            return "market closed for new entries"

        remaining = int((cutoff - now).total_seconds() / 60)
        return f"next {mins} minutes (closes in {remaining}m)"

    def _model_agreement(self, direction: str, timeframe: str) -> str:
        available = model_registry.get_available_timeframes()
        total = len(available)
        if total == 0:
            return "0/0"
        agree = 1
        return f"{agree}/{total}"

    def _position_sizing(
        self,
        price: float,
        stop_loss: float,
    ) -> tuple[float, int]:
        risk_amount = self.initial_cash * self.risk_pct
        risk_per_share = abs(price - stop_loss)
        if risk_per_share <= 0:
            return 0.0, 0

        qty = int(risk_amount / risk_per_share)
        max_qty = int((self.initial_cash * self.max_pos_pct) / price)
        qty = min(qty, max_qty)
        qty = max(0, qty)
        position_inr = round(qty * price, 2)
        return position_inr, qty

    async def predict(self, symbol: str, timeframe: str) -> dict:
        # Feature reads and prediction persistence can also block on disk. The
        # existing stores create their connections inside each method call.
        return await model_inference.run(self._predict_sync, symbol, timeframe)

    def _predict_sync(self, symbol: str, timeframe: str) -> dict:
        symbol = symbol.strip().upper()

        # Raw model prediction
        raw = predictor.predict(symbol, timeframe)
        if "error" in raw:
            return {"symbol": symbol, "timeframe": timeframe, "error": raw["error"]}

        direction_probs = raw["direction_probabilities"]
        predicted_return = float(raw["predicted_return_pct"]) / 100.0
        current_price = raw.get("current_price")
        model_metrics = raw.get("model_metrics", {})

        if not current_price:
            return {
                "symbol": symbol,
                "timeframe": timeframe,
                "error": "current price unavailable",
            }

        # Latest features
        feat_df = feature_store.get_latest(symbol, timeframe, rows=1)
        features = feat_df.to_dicts()[0] if not feat_df.is_empty() else {}

        atr = float(features.get("atr") or current_price * 0.01)

        # Determine primary direction
        up = float(direction_probs.get("up", 0.0))
        down = float(direction_probs.get("down", 0.0))
        sideways = float(direction_probs.get("sideways", 0.0))
        direction = max(
            [("up", up), ("down", down), ("sideways", sideways)], key=lambda x: x[1]
        )[0]

        # News sentiment
        news_data = news_db.get_symbol_sentiment(symbol)
        news_sentiment = float(news_data.get("score", 0.0))
        features["news_sentiment_score"] = news_sentiment

        # Risk assessment
        risk = risk_assessor.assess(features, direction)
        risk_level = risk["risk_level"]

        # Price targets
        targets = price_target_calculator.calculate(
            current_price, predicted_return, atr, direction
        )

        # Signal
        signal = signal_generator.generate(
            direction_probs, predicted_return, risk_level
        )

        # Position sizing
        position_inr, qty = self._position_sizing(current_price, targets["stop_loss"])

        # Profit filter
        passes, net_move = profit_filter.passes(predicted_return, current_price, qty)
        if not passes and signal != "HOLD":
            signal = "HOLD"

        # Confidence
        confidence = confidence_scorer.score(
            direction_probs, news_sentiment, risk, model_metrics
        )

        # Regime
        regime = self._detect_regime(features)

        # Model agreement
        agreement = self._model_agreement(direction, timeframe)

        # Entry window / timing
        entry_window = self._entry_window(timeframe)

        prediction = {
            "model_version": (model_registry.get_timeframe_entry(timeframe) or {}).get("version", "unknown"),
            "feature_as_of": str(features.get("ts") or features.get("date") or features.get("datetime") or "unknown"),
            "confidence_kind": "heuristic_score_not_probability",
            "symbol": symbol,
            "timeframe": timeframe,
            "current_price": round(current_price, 2),
            "direction": {
                "up": round(up * 100, 2),
                "sideways": round(sideways * 100, 2),
                "down": round(down * 100, 2),
            },
            "target_price": targets["target_price"],
            "target_bullish": targets["target_bullish"],
            "target_bearish": targets["target_bearish"],
            "confidence_range": targets["confidence_range"],
            "signal": signal,
            "entry_zone": targets["entry_zone"],
            "stop_loss": targets["stop_loss"],
            "target1": targets["target1"],
            "target2": targets["target2"],
            "risk_reward": targets["risk_reward"],
            "position_size_inr": position_inr,
            "quantity": qty,
            "entry_window": entry_window,
            "model_agreement": agreement,
            "news_sentiment": round(news_sentiment, 4),
            "confidence": round(confidence * 100, 2),
            "regime": regime,
            "risk_level": risk_level,
            "net_move_after_cost_pct": round(net_move * 100, 4),
            "predicted_return_pct": round(predicted_return * 100, 4),
            "predicted_at": datetime.now(IST).isoformat(),
        }

        # Save to store
        prediction_store.save(prediction)

        return prediction

    async def predict_all(self, timeframe: str) -> list[dict]:
        from app.core.config import get_stocks_config

        symbols = [
            str(s["symbol"]).strip().upper()
            for s in get_stocks_config()["universe"]["stocks"]
        ]
        results = []
        for sym in symbols:
            try:
                result = await self.predict(sym, timeframe)
                results.append(result)
            except Exception as e:
                logger.error(f"predict_all error {sym}: {e}")
                results.append({"symbol": sym, "timeframe": timeframe, "error": str(e)})
        return results


prediction_aggregator = PredictionAggregator()
