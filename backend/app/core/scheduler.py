# backend/app/core/scheduler.py

import asyncio
from datetime import datetime

import pytz

from app.core.logger import setup_logger

logger = setup_logger(__name__)

IST = pytz.timezone("Asia/Kolkata")


class TradoxScheduler:
    def __init__(self):
        self._tasks: list[asyncio.Task] = []
        self._running = False
        self._refresh_lock = asyncio.Lock()

    async def start(self):
        self._running = True
        logger.info("Scheduler started")
        self._tasks.append(asyncio.create_task(self._daily_loop()))

    async def _daily_loop(self):
        while self._running:
            now = datetime.now(IST)
            current_time = now.strftime("%H:%M")

            if current_time == "08:30":
                await self._job_pre_market()
            elif current_time == "15:45":
                await self._job_post_market()
            elif current_time == "09:15":
                await self._job_market_open()

            await asyncio.sleep(30)

    async def _job_pre_market(self):
        logger.info("Running pre-market job: 08:30 AM")
        try:
            from app.data_engine.broker.upstox_auth import upstox_auth

            upstox_auth.load_token_from_cache()
            if not upstox_auth.is_token_valid():
                logger.warning(
                    "Token invalid at pre-market. Manual re-auth may be needed."
                )
            else:
                logger.info("Token valid for today's trading")
                asyncio.create_task(self.refresh_daily_market_data(reason="pre_market"))
        except Exception as e:
            logger.error(f"Pre-market job error: {e}")

    async def _job_market_open(self):
        logger.info("Market opened: 09:15 AM")
        try:
            from app.data_engine.broker.upstox_websocket import upstox_websocket
            from app.data_engine.pipeline.universe_loader import universe_loader

            instrument_keys = universe_loader.get_all_instrument_keys()
            if instrument_keys and not upstox_websocket._is_connected:
                asyncio.create_task(upstox_websocket.connect(instrument_keys))
        except Exception as e:
            logger.error(f"Market open job error: {e}")

    async def refresh_daily_market_data(
        self,
        reason: str = "manual",
        rebuild_features: bool = True,
        max_symbols: int | None = None,
    ) -> dict:
        """
        Download latest daily bars for universe + rebuild day features.
        Used by: startup, pre-market, post-market EOD.
        """
        async with self._refresh_lock:
            summary = {
                "reason": reason,
                "token_ok": False,
                "symbols": 0,
                "candles_upserted": 0,
                "features_rebuilt": 0,
                "errors": 0,
            }
            logger.info(f"Market data refresh start ({reason})")

            try:
                from app.data_engine.broker.upstox_auth import upstox_auth

                upstox_auth.load_token_from_cache()
                token_ok = upstox_auth.is_token_valid()
                summary["token_ok"] = token_ok
                if not token_ok:
                    logger.warning(
                        f"Refresh ({reason}): no valid token — skip download"
                    )
                    return summary
            except Exception as e:
                logger.error(f"Refresh token check failed: {e}")
                return summary

            try:
                from app.data_engine.broker.upstox_historical import upstox_historical
                from app.data_engine.pipeline.universe_loader import universe_loader

                # Ensure instrument keys are loaded into memory
                if (
                    not universe_loader.get_symbols()
                    or not universe_loader.get_instrument_key("RELIANCE")
                ):
                    await universe_loader.load_instruments()

                symbols = list(universe_loader.get_symbols() or [])
                if max_symbols is not None:
                    symbols = symbols[: max(0, int(max_symbols))]
                summary["symbols"] = len(symbols)
                rate_delay = float(
                    getattr(upstox_historical, "_rate_delay", 0.5) or 0.5
                )

                for symbol in symbols:
                    key = universe_loader.get_instrument_key(symbol)
                    if not key:
                        continue
                    try:
                        n = await upstox_historical.download_daily_history(symbol, key)
                        summary["candles_upserted"] += int(n or 0)
                    except Exception as e:
                        summary["errors"] += 1
                        logger.debug(f"daily download {symbol}: {e}")
                    await asyncio.sleep(rate_delay)

                logger.info(
                    f"Refresh ({reason}): daily upserted={summary['candles_upserted']} "
                    f"symbols={summary['symbols']}"
                )
            except Exception as e:
                logger.error(f"Refresh daily download error: {e}")
                return summary

            if rebuild_features:
                try:
                    from app.data_engine.pipeline.universe_loader import universe_loader
                    from app.feature_engine.services.live_feature_service import (
                        live_feature_service,
                    )

                    symbols = list(universe_loader.get_symbols() or [])
                    if max_symbols is not None:
                        symbols = symbols[: max(0, int(max_symbols))]

                    for symbol in symbols:
                        try:
                            result = await live_feature_service.build_historical(
                                symbol, "day"
                            )
                            if result.get("stored") or result.get("is_valid"):
                                summary["features_rebuilt"] += 1
                            # keep memory latest in sync for predictor
                            try:
                                await live_feature_service.build_live(symbol, "day")
                            except Exception:
                                pass
                        except Exception as e:
                            summary["errors"] += 1
                            logger.debug(f"feature rebuild {symbol}: {e}")

                    logger.info(
                        f"Refresh ({reason}): features_rebuilt="
                        f"{summary['features_rebuilt']}/{len(symbols)}"
                    )
                except Exception as e:
                    logger.error(f"Refresh feature rebuild error: {e}")

            logger.info(f"Market data refresh done ({reason}): {summary}")
            return summary

    async def _job_post_market(self):
        """15:45 PM — Post-market EOD pipeline."""
        logger.info("Running post-market EOD job: 15:45 PM")

        # 1. Flush in-memory candles
        try:
            from app.data_engine.pipeline.universe_loader import universe_loader
            from app.data_engine.storage.memory_buffer import memory_buffer
            from app.data_engine.storage.sqlite_handler import SQLiteHandler

            db = SQLiteHandler()
            symbols = universe_loader.get_symbols()
            intervals = ["1minute", "5minute", "15minute", "30minute"]

            for symbol in symbols:
                for interval in intervals:
                    candles = memory_buffer.get_latest_candles(symbol, interval, n=500)
                    closed_candles = [c for c in candles if c.is_closed]
                    if closed_candles:
                        candle_dicts = [
                            {
                                "datetime": c.datetime,
                                "open": c.open,
                                "high": c.high,
                                "low": c.low,
                                "close": c.close,
                                "volume": c.volume,
                            }
                            for c in closed_candles
                        ]
                        await db.upsert_intraday_candles(symbol, interval, candle_dicts)

            logger.info("Post-market flush to SQLite completed")
        except Exception as e:
            logger.error(f"Post-market candle flush error: {e}")

        # 2–3. Daily bars + day features
        await self.refresh_daily_market_data(reason="eod", rebuild_features=True)

        # 4. Audit + multi-horizon
        try:
            from app.data_engine.pipeline.universe_loader import universe_loader
            from app.prediction_engine.multi_horizon_generator import (
                multi_horizon_generator,
            )
            from app.prediction_engine.prediction_auditor import prediction_auditor

            logger.info("Running audit resolve + multi-horizon forecasts...")
            resolve_result = await prediction_auditor.auto_resolve_matured_predictions()
            logger.info(f"Audit resolve result: {resolve_result}")

            symbols = universe_loader.get_symbols()
            forecast_count = 0
            for sym in symbols[:50]:
                try:
                    await multi_horizon_generator.generate_symbol_forecasts(
                        sym, log_to_audit=True
                    )
                    forecast_count += 1
                except Exception as e:
                    logger.debug(f"EOD forecast {sym}: {e}")

            prediction_auditor.export_pivoted_csv()
            logger.info(
                f"EOD complete: {forecast_count} forecasts, "
                f"{resolve_result.get('resolved', 0)} resolved"
            )
        except Exception as e:
            logger.error(f"Post-market multi-horizon job failed: {e}")

    async def stop(self):
        self._running = False
        for task in self._tasks:
            task.cancel()
        logger.info("Scheduler stopped")


scheduler = TradoxScheduler()
