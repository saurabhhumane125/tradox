import asyncio
import sys
from pathlib import Path

# Add backend directory to sys.path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.core.config import get_stocks_config, load_yaml_config
from app.core.logger import setup_logger
from app.data_engine.broker.upstox_auth import upstox_auth
from app.data_engine.broker.upstox_historical import upstox_historical
from app.data_engine.pipeline.universe_loader import universe_loader
from app.data_engine.storage.sqlite_handler import SQLiteHandler
from app.feature_engine.services.live_feature_service import LiveFeatureService

logger = setup_logger("backfill_new_universe")


async def main():
    # 0. Load cached token explicitly for standalone script execution
    token_loaded = upstox_auth.load_token_from_cache()
    if not token_loaded or not upstox_auth.is_token_valid():
        logger.error(
            "Upstox token is missing or expired! Please visit http://127.0.0.1:8000/auth/upstox/login first."
        )
        return

    logger.info("Upstox token loaded successfully.")

    # 1. Load Upstox instrument mapping
    logger.info("Loading instrument universe mapping...")
    await universe_loader.load_instruments()

    stocks_cfg = get_stocks_config()["universe"]["stocks"]
    all_symbols = [str(s["symbol"]).strip().upper() for s in stocks_cfg]

    feat_cfg = load_yaml_config("feature_config.yaml")
    tfs = feat_cfg["intervals"]["enabled"]

    db = SQLiteHandler()
    fsvc = LiveFeatureService()

    for i, symbol in enumerate(all_symbols, 1):
        instrument_key = universe_loader.get_instrument_key(symbol)
        if not instrument_key:
            logger.warning(
                f"[{i}/{len(all_symbols)}] {symbol} — Missing instrument key! Skipping..."
            )
            continue

        logger.info(
            f"[{i}/{len(all_symbols)}] {symbol} ({instrument_key}) — fetching historical"
        )

        # 2. Download Daily History
        try:
            await upstox_historical.download_daily_history(symbol, instrument_key)
        except Exception as e:
            logger.error(f"{symbol} daily fetch error: {e}")

        # 3. Download Intraday History
        for tf in tfs:
            if tf == "day":
                continue
            try:
                await upstox_historical.download_intraday_history(
                    symbol, instrument_key, tf
                )
            except Exception as e:
                logger.error(f"{symbol} {tf} fetch error: {e}")

        # 4. Build features safely
        for tf in tfs:
            try:
                raw_candles = (
                    await db.get_daily_candles(symbol, days=30)
                    if tf == "day"
                    else await db.get_intraday_candles(symbol, tf, days=10)
                )
                if raw_candles.is_empty():
                    logger.warning(
                        f"Skipping feature build for {symbol} {tf}: No raw candles"
                    )
                    continue

                r = await fsvc.build_historical(symbol, tf)
                logger.info(
                    f"   {tf} rows={r.get('rows', 0)} valid={r.get('is_valid', False)}"
                )
            except Exception as e:
                logger.error(f"{symbol} {tf} feature build error: {e}")

    logger.info("Backfill complete.")


if __name__ == "__main__":
    asyncio.run(main())
