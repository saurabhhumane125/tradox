# backend/app/prediction_engine/multi_horizon_generator.py

import os

import numpy as np
import polars as pl

from app.core.logger import setup_logger
from app.core.inference_executor import model_inference
from app.feature_engine.feature_store import feature_store
from app.feature_engine.features.institutional_flow import institutional_flow
from app.model_engine.inference.gru_runner import gru_runner
from app.model_engine.inference.lstm_runner import lstm_runner
from app.news_engine.news_db import news_db
from app.prediction_engine.aggregator import prediction_aggregator
from app.prediction_engine.prediction_auditor import prediction_auditor
from app.prediction_engine.forecast_quality import forecast_quality

logger = setup_logger(__name__)


class MultiHorizonGenerator:
    """
    Generates multi-day swing forecasts (T+1 to T+30 days) by fusing:
    1. LightGBM Regressor/Classifier
    2. PyTorch BiGRU Neural Network (Dual ONNX/PyTorch Engine)
    3. PyTorch BiLSTM Neural Network (Controlled 5th brain, auto-off if weights absent)
    4. FII/DII Flow Context
    5. News Sentiment
    """

    HORIZONS = [1, 3, 7, 14, 30]

    def __init__(self):
        self._feature_names: list[str] | None = None
        self._load_feature_names()

    def _load_feature_names(self):
        npz_path = "D:/tradox/models/datasets/sequences/day_sequence.npz"
        if os.path.exists(npz_path):
            try:
                data = np.load(npz_path, allow_pickle=True)
                if "feature_names" in data:
                    self._feature_names = [str(c) for c in data["feature_names"]]
            except Exception as e:
                logger.debug(f"Could not load sequence feature names: {e}")

    def _build_sequence_tensor(self, symbol: str, tf: str = "day") -> np.ndarray | None:
        """Shared sequence prep used by GRU + LSTM. Returns (1, 60, F) float32."""
        try:
            df = feature_store.load_historical(symbol, tf)
            if df.is_empty() or df.height < 60:
                df = feature_store.get_latest(symbol, tf, rows=70)
            if df.is_empty() or df.height < 60:
                return None

            if not self._feature_names:
                self._load_feature_names()

            if self._feature_names:
                existing_cols = set(df.columns)
                missing = [c for c in self._feature_names if c not in existing_cols]
                if missing:
                    df = df.with_columns([pl.lit(0.0).alias(m) for m in missing])
                seq_df = df.tail(60).select(self._feature_names)
            else:
                drop_cols = {
                    "ts",
                    "date",
                    "datetime",
                    "symbol",
                    "timeframe",
                    "sector",
                    "market_cap",
                }
                num_cols = [
                    c
                    for c in df.columns
                    if c not in drop_cols
                    and df[c].dtype not in (pl.Utf8, pl.Categorical, pl.Boolean)
                ]
                seq_df = df.tail(60).select(num_cols)

            seq_data = seq_df.to_pandas().fillna(0.0).values
            seq_data = np.nan_to_num(seq_data, nan=0.0, posinf=0.0, neginf=0.0).astype(
                np.float32
            )
            return np.expand_dims(seq_data, axis=0)
        except Exception as e:
            logger.error(
                f"Sequence tensor build failed for {symbol}: {e}", exc_info=True
            )
            return None

    def _get_gru_prediction(self, symbol: str, tf: str = "day") -> dict | None:
        seq_tensor = self._build_sequence_tensor(symbol, tf)
        if seq_tensor is None:
            return None
        try:
            return gru_runner.predict(tf, seq_tensor)
        except Exception as e:
            logger.error(f"GRU prediction failed for {symbol}: {e}", exc_info=True)
            return None

    def _get_lstm_prediction(self, symbol: str, tf: str = "day") -> dict | None:
        """Controlled LSTM brain — silently returns None if weights not deployed."""
        if getattr(lstm_runner, "model", None) is None:
            return None
        seq_tensor = self._build_sequence_tensor(symbol, tf)
        if seq_tensor is None:
            return None
        try:
            return lstm_runner.predict(tf, seq_tensor)
        except Exception as e:
            logger.debug(f"LSTM prediction failed for {symbol}: {e}")
            return None

    def _get_daily_row(self, symbol: str) -> dict | None:
        df = feature_store.load_historical(symbol, "day")
        if df.is_empty():
            df = feature_store.get_latest(symbol, "day", rows=1)
        if df.is_empty():
            return None
        return df.to_dicts()[-1]

    async def generate_symbol_forecasts(
        self, symbol: str, log_to_audit: bool = True
    ) -> dict:
        symbol = symbol.upper()
        row = await model_inference.run(self._get_daily_row, symbol)
        if row is None:
            return {"error": f"No daily features found for {symbol}"}
        # 1. LightGBM Base Prediction
        base_pred = await prediction_aggregator.predict(symbol, "day")
        if base_pred.get("error"):
            return {"symbol": symbol, "error": base_pred["error"], "forecasts": {}}
        return await model_inference.run(
            self._fuse_forecasts, symbol, row, base_pred, log_to_audit
        )

    def _fuse_forecasts(
        self, symbol: str, row: dict, base_pred: dict, log_to_audit: bool
    ) -> dict:
        cur_price = float(row.get("close") or 0)
        base_ret = float(base_pred.get("predicted_return_pct") or 0) / 100.0

        models_used = ["LightGBM"]

        # 2. GRU Neural Network Prediction
        gru_pred = self._get_gru_prediction(symbol, "day")
        gru_signal_boost = 0.0
        if gru_pred:
            engine_name = f"GRU_{gru_pred.get('engine', 'NN')}"
            models_used.append(engine_name)
            gru_up = float(gru_pred.get("up", 0))
            gru_down = float(gru_pred.get("down", 0))
            gru_signal_boost = (gru_up - gru_down) * 0.01  # ±1% max

        # 2b. LSTM Neural Network Prediction (controlled, low weight, auto-off if missing)
        lstm_pred = self._get_lstm_prediction(symbol, "day")
        lstm_signal_boost = 0.0
        if lstm_pred:
            engine_name = f"LSTM_{lstm_pred.get('engine', 'NN')}"
            models_used.append(engine_name)
            lstm_up = float(lstm_pred.get("up", 0))
            lstm_down = float(lstm_pred.get("down", 0))
            lstm_signal_boost = (
                lstm_up - lstm_down
            ) * 0.008  # ±0.8% max, capped below GRU

        # 3. News & Institutional flow modifiers
        news = news_db.get_symbol_sentiment(symbol)
        news_score = float(news.get("score") or 0)
        if news_score != 0:
            models_used.append("FinBERT_News")

        flow = institutional_flow.latest_signal()
        flow_sig = flow.get("signal", "NEUTRAL")
        flow_modifier = (
            0.005 if "BULL" in flow_sig else (-0.005 if "BEAR" in flow_sig else 0.0)
        )
        if flow_modifier != 0:
            models_used.append("FII_Flow")

        forecasts: dict[str, dict] = {}
        quality = forecast_quality(row, base_pred, models_used)

        for h in self.HORIZONS:
            time_factor = float(np.sqrt(h))
            combined_return_pct = (
                (base_ret * time_factor)
                + (gru_signal_boost * time_factor)
                + (lstm_signal_boost * time_factor)
                + (news_score * 0.003 * time_factor)
                + flow_modifier
            )

            target_price = round(cur_price * (1.0 + combined_return_pct), 2)
            direction = (
                "UP"
                if combined_return_pct > 0.005
                else ("DOWN" if combined_return_pct < -0.005 else "SIDEWAYS")
            )
            confidence = round(
                min(
                    90.0,
                    max(
                        40.0,
                        float(base_pred.get("confidence", 50)) + (abs(news_score) * 10),
                    ),
                ),
                2,
            )

            forecasts[f"T+{h}d"] = {
                "horizon_days": h,
                "direction": direction,
                "target_price": target_price,
                "expected_return_pct": round(combined_return_pct * 100, 2),
                "confidence_pct": confidence,
            }

            if log_to_audit:
                prediction_auditor.log_forecast(
                    symbol=symbol,
                    start_price=cur_price,
                    horizon_days=h,
                    predicted_direction=direction,
                    predicted_target=target_price,
                    confidence_pct=confidence,
                    models_used=models_used + [
                        "audit_immutable_v1",
                        f"LightGBM_version:{base_pred.get('model_version', 'unknown')}",
                        f"feature_as_of:{quality['feature_as_of']}",
                    ],
                )

        return {
            "symbol": symbol,
            "current_price": cur_price,
            "models_fused": models_used,
            "forecasts": forecasts,
            "quality": quality,
        }


multi_horizon_generator = MultiHorizonGenerator()
