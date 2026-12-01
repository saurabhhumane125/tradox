import asyncio

from app.core.config import get_stocks_config, load_yaml_config
from app.core.logger import setup_logger
from app.feature_engine.services.live_feature_service import LiveFeatureService

logger = setup_logger("build_phase2_features_all")


async def main():
    stocks_cfg = get_stocks_config()["universe"]["stocks"]
    symbols = [str(s["symbol"]).strip().upper() for s in stocks_cfg]

    feature_cfg = load_yaml_config("feature_config.yaml")
    timeframes = feature_cfg["intervals"]["enabled"]

    service = LiveFeatureService()

    total = len(symbols) * len(timeframes)
    done = 0

    for symbol in symbols:
        for timeframe in timeframes:
            done += 1
            try:
                result = await service.build_historical(symbol, timeframe)
                logger.info(
                    f"[{done}/{total}] {symbol} {timeframe} "
                    f"rows={result.get('rows', 0)} "
                    f"valid={result.get('is_valid', False)}"
                )
            except Exception as e:
                logger.error(f"[{done}/{total}] FAILED {symbol} {timeframe}: {e}")
                continue

    logger.info("Phase 2 feature build complete for all symbols.")


if __name__ == "__main__":
    asyncio.run(main())
