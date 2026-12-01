"""Refresh closed daily data, features, forecasts and audits in that order.

Run from backend with ..\\.venv\\Scripts\\python.exe scripts/refresh_daily_audit.py.
Uses existing services; does not train models or place orders.
"""
import asyncio
import argparse
from collections import Counter
from datetime import datetime
import json
from pathlib import Path
import sys
from zoneinfo import ZoneInfo

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.scheduler import scheduler
from app.data_engine.broker.upstox_auth import upstox_auth
from app.data_engine.pipeline.universe_loader import universe_loader
from app.data_engine.broker.upstox_historical import upstox_historical
from app.prediction_engine.multi_horizon_generator import multi_horizon_generator
from app.prediction_engine.prediction_auditor import prediction_auditor


async def main(selected_symbols=None, all_timeframes=False):
    upstox_auth.load_token_from_cache()
    if not upstox_auth.is_token_valid():
        raise RuntimeError("Authenticate at http://127.0.0.1:8000/auth/upstox/login")
    await universe_loader.load_instruments()
    symbols = selected_symbols or universe_loader.get_symbols()
    if any(s not in universe_loader.get_symbols() for s in symbols):
        raise ValueError("Requested symbol is not in the configured universe")
    report = {"started_at": datetime.now(ZoneInfo("Asia/Kolkata")).isoformat()}
    if selected_symbols:
        from app.feature_engine.services.live_feature_service import live_feature_service
        summary = {"symbols": len(symbols), "candles_upserted": 0, "features_rebuilt": 0, "errors": 0}
        for symbol in symbols:
            instrument = universe_loader.get_instrument_key(symbol)
            if not instrument:
                summary["errors"] += 1
                continue
            summary["candles_upserted"] += await upstox_historical.download_daily_history(symbol, instrument)
            result = await live_feature_service.build_historical(symbol, "day")
            await live_feature_service.build_live(symbol, "day")
            summary["features_rebuilt"] += int(bool(result.get("stored") or result.get("is_valid")))
        report["refresh"] = summary
    else:
        report["refresh"] = await scheduler.refresh_daily_market_data(reason="manual_daily_audit")
    if all_timeframes:
        from app.core.config import load_yaml_config
        from app.feature_engine.services.live_feature_service import live_feature_service
        from app.prediction_engine.aggregator import prediction_aggregator
        timeframes = [tf for tf in load_yaml_config("feature_config.yaml")["intervals"]["enabled"] if tf != "day"]
        intraday = {"features_rebuilt": 0, "predictions": 0, "closed_session_bars": 0, "failures": [], "latest_dates": {tf: Counter() for tf in timeframes}}
        for symbol in symbols:
            key = universe_loader.get_instrument_key(symbol)
            if not key:
                intraday["failures"].append(f"{symbol}: missing instrument")
                continue
            for tf in timeframes:
                try:
                    await upstox_historical.download_intraday_history(symbol, key, tf)
                    now = datetime.now(ZoneInfo("Asia/Kolkata"))
                    if now.hour >= 16 and tf in ("1minute", "30minute"):
                        # Historical endpoints may publish today's bars later.
                        # Persist actual broker intraday bars only after close;
                        # daily official closes remain on the historical path.
                        from app.data_engine.services.session_market_service import session_market_service
                        from app.data_engine.pipeline.data_validator import data_validator
                        session = await session_market_service._fetch_candles(key, tf)
                        closed = [bar for bar in session if bar["datetime"][:10] == now.date().isoformat()
                                  and "09:15:00" <= bar["datetime"][11:] < "15:30:00"]
                        valid = data_validator.validate_intraday_candles(symbol, tf, closed)
                        intraday["closed_session_bars"] += await upstox_historical.db.upsert_intraday_candles(symbol, tf, valid)
                    built = await live_feature_service.build_historical(symbol, tf)
                    await live_feature_service.build_live(symbol, tf)
                    intraday["features_rebuilt"] += int(bool(built.get("stored") or built.get("is_valid")))
                    prediction = await prediction_aggregator.predict(symbol, tf)
                    if prediction.get("error"):
                        intraday["failures"].append(f"{symbol}/{tf}: prediction unavailable")
                    else:
                        intraday["predictions"] += 1
                    latest = await upstox_historical.db.get_latest_intraday_datetime(symbol, tf)
                    intraday["latest_dates"][tf][str(latest)[:10]] += 1
                except Exception as exc:
                    intraday["failures"].append(f"{symbol}/{tf}: {type(exc).__name__}")
            print(f"Intraday complete: {symbol}", flush=True)
        report["intraday"] = intraday
    dates = Counter()
    failed = []
    forecasts = 0
    for symbol in symbols:
        candles = await upstox_historical.db.get_daily_candles(symbol, 7)
        latest = str(candles.sort("date").tail(1)["date"][0])[:10] if not candles.is_empty() else "missing"
        dates[latest] += 1
        try:
            result = await multi_horizon_generator.generate_symbol_forecasts(symbol, log_to_audit=True)
            if result.get("error") or not result.get("forecasts"):
                failed.append(symbol)
            else:
                forecasts += 1
        except Exception:
            failed.append(symbol)
        print(f"Forecast {symbol}: daily_asof={latest}", flush=True)
    report["latest_daily_dates"] = dict(dates)
    report["forecast_symbols"] = forecasts
    report["forecast_failures"] = failed
    report["audit"] = await prediction_auditor.auto_resolve_matured_predictions()
    report["csv"] = prediction_auditor.export_pivoted_csv()
    report["completed_at"] = datetime.now(ZoneInfo("Asia/Kolkata")).isoformat()
    filename = "daily-refresh-supplement.json" if selected_symbols else "daily-refresh-result.json"
    destination = Path(__file__).resolve().parents[2] / "logs" / filename
    destination.write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2), flush=True)
    if report["refresh"]["errors"] or failed or report.get("intraday", {}).get("failures"):
        raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--symbols", nargs="+", help="Refresh only these configured symbols")
    parser.add_argument("--all-timeframes", action="store_true", help="Also refresh intraday data, features and predictions")
    args = parser.parse_args()
    asyncio.run(main([s.strip().upper() for s in args.symbols] if args.symbols else None, args.all_timeframes))
