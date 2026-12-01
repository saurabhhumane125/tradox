import polars as pl

from app.core.config import load_yaml_config
from app.core.logger import setup_logger
from app.data_engine.storage.memory_buffer import memory_buffer
from app.data_engine.storage.sqlite_handler import SQLiteHandler
from app.feature_engine.feature_store import feature_store
from app.feature_engine.features.institutional_flow import institutional_flow
from app.feature_engine.features.market_context import MarketContextFeatureService
from app.feature_engine.features.multi_timeframe import MultiTimeframeFeatureService
from app.feature_engine.features.options_flow import options_flow
from app.feature_engine.features.stock_identity import StockIdentityCalculator
from app.feature_engine.features.time_features import TimeFeatureCalculator
from app.feature_engine.indicators.custom import CustomFeatureCalculator
from app.feature_engine.indicators.momentum import MomentumFeatureCalculator
from app.feature_engine.indicators.trend import TrendFeatureCalculator
from app.feature_engine.indicators.volatility import VolatilityFeatureCalculator
from app.feature_engine.indicators.volume import VolumeFeatureCalculator
from app.feature_engine.patterns.candlestick import CandlestickPatternCalculator
from app.feature_engine.services.feature_pipeline import FeaturePipeline

logger = setup_logger(__name__)


class LiveFeatureService:
    def __init__(self):
        self.cfg = load_yaml_config("feature_config.yaml")
        self.db = SQLiteHandler()
        self.pipeline = FeaturePipeline(
            [
                TrendFeatureCalculator(),
                MomentumFeatureCalculator(),
                VolatilityFeatureCalculator(),
                VolumeFeatureCalculator(),
                CustomFeatureCalculator(),
                CandlestickPatternCalculator(),
                TimeFeatureCalculator(),
                StockIdentityCalculator(),
            ]
        )
        self.mtf = MultiTimeframeFeatureService()
        self.market_ctx = MarketContextFeatureService()

    def _lookback_days(self, timeframe: str) -> int:
        return int(
            self.cfg.get("live_source", {})
            .get("db_lookback_days", {})
            .get(timeframe, 30)
        )

    async def _load_raw(self, symbol: str, timeframe: str) -> pl.DataFrame:
        symbol = symbol.strip().upper()

        if timeframe == "day":
            return await self.db.get_daily_candles(symbol, self._lookback_days("day"))

        db_df = await self.db.get_intraday_candles(
            symbol, timeframe, self._lookback_days(timeframe)
        )

        candles = memory_buffer.get_latest_candles(symbol, timeframe, n=300)
        mem_rows = []
        for c in candles:
            if self.cfg["engine"]["compute_on_closed_candle_only"] and not c.is_closed:
                continue
            mem_rows.append(
                {
                    "datetime": c.datetime,
                    "open": c.open,
                    "high": c.high,
                    "low": c.low,
                    "close": c.close,
                    "volume": c.volume,
                }
            )

        mem_df = pl.DataFrame(mem_rows) if mem_rows else pl.DataFrame()

        if db_df.is_empty() and mem_df.is_empty():
            return pl.DataFrame()

        if db_df.is_empty():
            combined = mem_df
        elif mem_df.is_empty():
            combined = db_df
        else:
            combined = pl.concat([db_df, mem_df], how="vertical_relaxed")

        if "datetime" in combined.columns:
            combined = combined.unique(subset=["datetime"], keep="last").sort(
                "datetime"
            )

        return combined

    async def build_live(self, symbol: str, timeframe: str) -> dict:
        raw_df = await self._load_raw(symbol, timeframe)
        if raw_df.is_empty():
            return {
                "symbol": symbol.upper(),
                "timeframe": timeframe,
                "rows": 0,
                "is_valid": False,
                "issues": ["no raw data available"],
            }

        result = self.pipeline.run_live(symbol, timeframe, raw_df)
        latest_df = feature_store.get_latest(symbol, timeframe, rows=200)
        latest_df = self.mtf.enrich(symbol, timeframe, latest_df)
        latest_df = self.market_ctx.enrich(symbol, timeframe, latest_df)
        latest_df = institutional_flow.enrich_polars(latest_df)
        latest_df = options_flow.enrich_polars(
            latest_df, symbol=symbol
        )  # in build_live
        feature_store.set_latest(symbol, timeframe, latest_df)

        result["latest_rows_cached"] = latest_df.height
        return result

    async def build_historical(self, symbol: str, timeframe: str) -> dict:
        symbol = symbol.strip().upper()

        if timeframe == "day":
            raw_df = await self.db.get_daily_candles(symbol, self._lookback_days("day"))
        else:
            raw_df = await self.db.get_intraday_candles(
                symbol, timeframe, self._lookback_days(timeframe)
            )

        if raw_df.is_empty():
            return {
                "symbol": symbol,
                "timeframe": timeframe,
                "rows": 0,
                "is_valid": False,
                "issues": ["no historical raw data available"],
            }

        result = self.pipeline.run_historical(symbol, timeframe, raw_df)
        hist_df = feature_store.load_historical(symbol, timeframe)
        hist_df = self.mtf.enrich(symbol, timeframe, hist_df)
        hist_df = institutional_flow.enrich_polars(hist_df)
        hist_df = options_flow.enrich_polars(
            hist_df, symbol=symbol
        )  # in build_historical
        feature_store.save_historical(symbol, timeframe, hist_df)

        result["stored"] = True
        return result

    async def build_historical_from_df(
        self, symbol: str, timeframe: str, raw_df: pl.DataFrame
    ) -> dict:
        if raw_df.is_empty():
            return {
                "symbol": symbol,
                "timeframe": timeframe,
                "rows": 0,
                "is_valid": False,
                "issues": ["no raw data provided"],
            }

        result = self.pipeline.run_live(symbol, timeframe, raw_df)
        latest_df = feature_store.get_latest(symbol, timeframe, rows=200)
        latest_df = self.mtf.enrich(symbol, timeframe, latest_df)
        latest_df = self.market_ctx.enrich(symbol, timeframe, latest_df)
        latest_df = institutional_flow.enrich_polars(latest_df)
        latest_df = options_flow.enrich_polars(
            latest_df, symbol=symbol
        )  # in build_historical_from_df
        feature_store.set_latest(symbol, timeframe, latest_df)
        result["latest_rows_cached"] = latest_df.height
        return result


live_feature_service = LiveFeatureService()
