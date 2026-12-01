"""Exercise the real forecast service with isolated model/store substitutes."""
import asyncio
import importlib.util
import math
from pathlib import Path
import sys
import threading
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

def module(name, **values):
    result = ModuleType(name)
    result.__dict__.update(values)
    return result


class ForecastOffloadingTests(unittest.IsolatedAsyncioTestCase):
    async def test_scheduled_training_yields_and_promotes_on_model_lane(self):
        from app.core.inference_executor import model_inference

        started, finish = threading.Event(), threading.Event()
        main_thread = threading.get_ident()
        threads = {}
        candidates = {"day": {"ok": True}}

        def train(tfs):
            threads["training"] = threading.get_ident()
            started.set()
            finish.wait(2)
            return candidates

        cfg = {"enabled": True, "intraday_cron_days": 7, "swing_cron_days": 7,
               "on_drift_trigger": False, "timeframes_local": ["day"]}
        replacements = {
            "app.core.config": module("config", load_yaml_config=lambda _: {"retrain": cfg}),
            "app.core.logger": module("logger", setup_logger=lambda _: Mock()),
            "app.mlops.lgbm_retrainer": module("trainer", lgbm_retrainer=SimpleNamespace(retrain=train)),
            "app.mlops.model_deployer": module("deployer", model_deployer=Mock()),
            "app.monitoring.alert_manager": module("alerts", alert_manager=Mock()),
            "app.monitoring.model_monitor": module("monitor", model_monitor=Mock()),
        }
        source = Path(__file__).parents[1] / "mlops" / "retrain_scheduler.py"
        spec = importlib.util.spec_from_file_location("isolated_retraining", source)
        loaded = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, replacements):
            spec.loader.exec_module(loaded)
        scheduler = loaded.retrain_scheduler
        promoted = asyncio.Event()
        loop = asyncio.get_running_loop()

        def promote(tfs, result):
            threads["promotion"] = threading.get_ident()
            self.assertEqual(tfs, ["day"])
            self.assertIs(result, candidates)
            loop.call_soon_threadsafe(promoted.set)

        scheduler._promote_candidates = promote
        scheduler.start()
        try:
            for _ in range(100):
                if started.is_set():
                    break
                await asyncio.sleep(.005)
            self.assertTrue(started.is_set())
            self.assertNotEqual(threads["training"], main_thread)
            finish.set()
            await asyncio.wait_for(promoted.wait(), 2)
            model_thread = await model_inference.run(threading.get_ident)
            self.assertEqual(threads["promotion"], model_thread)
            self.assertNotEqual(threads["training"], model_thread)
        finally:
            finish.set()
            scheduler.stop()
            scheduler._task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await scheduler._task

    async def test_indexing_does_not_block_loop_and_stops_between_batches(self):
        replacements = {
            "app.core.logger": module("logger", setup_logger=lambda _: Mock()),
            "app.assistant.rag_store": module("rag", rag_store=Mock()),
        }
        source = Path(__file__).parents[1] / "assistant" / "rag_indexer.py"
        spec = importlib.util.spec_from_file_location("isolated_indexer", source)
        loaded = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, replacements):
            spec.loader.exec_module(loaded)
        indexer = loaded.rag_indexer
        started = threading.Event()
        finish = threading.Event()

        def slow_embeddings():
            started.set()
            finish.wait(2)
            return {}

        indexer.run_once = slow_embeddings
        indexer.start()
        try:
            for _ in range(100):
                if started.is_set():
                    break
                await asyncio.sleep(.005)
            self.assertTrue(started.is_set())
            self.assertFalse(indexer._task.done())
            indexer.stop()
            self.assertTrue(indexer._stop_requested.is_set())
            with self.assertRaises(asyncio.CancelledError):
                await indexer._task
        finally:
            finish.set()
            indexer.stop()

    async def test_fusion_preserves_horizons_weights_and_audit_flag(self):
        main_thread = threading.get_ident()
        worker_threads = []
        audit = Mock()
        logger = Mock()
        frame = SimpleNamespace(is_empty=lambda: False, to_dicts=lambda: [{"close": 100}])

        def historical(*_):
            worker_threads.append(threading.get_ident())
            return frame

        async def base_prediction(*_):
            return {"predicted_return_pct": 2, "confidence": 72}

        replacements = {
            "app.core.logger": module("logger", setup_logger=lambda _: logger),
            "app.feature_engine.feature_store": module("features", feature_store=SimpleNamespace(load_historical=historical)),
            "app.feature_engine.features.institutional_flow": module("flow", institutional_flow=SimpleNamespace(latest_signal=lambda: {"signal": "BULL"})),
            "app.model_engine.inference.gru_runner": module("gru", gru_runner=Mock()),
            "app.model_engine.inference.lstm_runner": module("lstm", lstm_runner=Mock()),
            "app.news_engine.news_db": module("news", news_db=SimpleNamespace(get_symbol_sentiment=lambda _: {"score": 0.25})),
            "app.prediction_engine.aggregator": module("aggregator", prediction_aggregator=SimpleNamespace(predict=base_prediction)),
            "app.prediction_engine.prediction_auditor": module("audit", prediction_auditor=audit),
            "polars": module("polars"),
        }
        source = Path(__file__).parents[1] / "prediction_engine" / "multi_horizon_generator.py"
        spec = importlib.util.spec_from_file_location("isolated_forecast", source)
        loaded = importlib.util.module_from_spec(spec)
        with patch.dict(sys.modules, replacements), patch("os.path.exists", return_value=False):
            spec.loader.exec_module(loaded)
        service = loaded.multi_horizon_generator

        def gru(*_):
            worker_threads.append(threading.get_ident())
            return {"up": .7, "down": .2, "engine": "test"}

        def lstm(*_):
            worker_threads.append(threading.get_ident())
            return {"up": .6, "down": .3, "engine": "test"}

        service._get_gru_prediction = gru
        service._get_lstm_prediction = lstm
        result = await service.generate_symbol_forecasts("reliance", log_to_audit=False)
        self.assertEqual(result["symbol"], "RELIANCE")
        self.assertEqual(len(result["models_fused"]), 5)
        self.assertEqual(list(result["forecasts"]), ["T+1d", "T+3d", "T+7d", "T+14d", "T+30d"])
        for horizon in [1, 3, 7, 14, 30]:
            # Original fusion contract, including the guarded 0.008 LSTM weight.
            expected = (.02 + (.7 - .2) * .01 + (.6 - .3) * .008 + .25 * .003) * math.sqrt(horizon) + .005
            forecast = result["forecasts"][f"T+{horizon}d"]
            self.assertEqual(forecast["target_price"], round(100 * (1 + expected), 2))
            self.assertEqual(forecast["expected_return_pct"], round(expected * 100, 2))
            self.assertEqual(forecast["confidence_pct"], 74.5)
        audit.log_forecast.assert_not_called()
        self.assertTrue(worker_threads)
        self.assertTrue(all(worker != main_thread for worker in worker_threads))
        await service.generate_symbol_forecasts("reliance", log_to_audit=True)
        self.assertEqual(audit.log_forecast.call_count, 5)


if __name__ == "__main__":
    unittest.main()
