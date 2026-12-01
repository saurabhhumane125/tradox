import asyncio

from app.data_engine.storage.sqlite_handler import SQLiteHandler
from app.feature_engine.indicators.custom import CustomFeatureCalculator
from app.feature_engine.indicators.momentum import MomentumFeatureCalculator
from app.feature_engine.indicators.trend import TrendFeatureCalculator
from app.feature_engine.indicators.volatility import VolatilityFeatureCalculator
from app.feature_engine.indicators.volume import VolumeFeatureCalculator
from app.feature_engine.services.feature_pipeline import FeaturePipeline


async def main():
    db = SQLiteHandler()
    df = await db.get_daily_candles("RELIANCE", 300)

    pipe = FeaturePipeline(
        [
            TrendFeatureCalculator(),
            MomentumFeatureCalculator(),
            VolatilityFeatureCalculator(),
            VolumeFeatureCalculator(),
            CustomFeatureCalculator(),
        ]
    )

    result = pipe.run_historical("RELIANCE", "day", df)
    print(result)


if __name__ == "__main__":
    asyncio.run(main())
