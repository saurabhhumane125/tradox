import polars as pl

from app.core.logger import setup_logger
from app.feature_engine.feature_store import feature_store

logger = setup_logger(__name__)


class MultiTimeframeFeatureService:
    """
    Adds daily context to intraday features if daily feature parquet exists.
    """

    def enrich(self, symbol: str, timeframe: str, df: pl.DataFrame) -> pl.DataFrame:
        if df.is_empty() or timeframe == "day":
            return df

        daily_df = feature_store.load_historical(symbol, "day")
        if daily_df.is_empty() or "ts" not in daily_df.columns:
            return df

        required = [
            c for c in ["ts", "ema_9", "ema_21", "rsi", "adx"] if c in daily_df.columns
        ]
        if "ts" not in required:
            return df

        daily_ctx = daily_df.select(required).with_columns(
            [pl.col("ts").dt.date().alias("trade_date")]
        )

        daily_ctx = daily_ctx.with_columns(
            [
                (
                    pl.when(
                        ("ema_9" in daily_ctx.columns)
                        and ("ema_21" in daily_ctx.columns)
                    )
                    .then(0)
                    .otherwise(0)
                ).alias("_tmp_placeholder")
            ]
        ).drop("_tmp_placeholder")

        if "ema_9" in daily_ctx.columns and "ema_21" in daily_ctx.columns:
            daily_ctx = daily_ctx.with_columns(
                [
                    (pl.col("ema_9") > pl.col("ema_21"))
                    .cast(pl.Int8)
                    .alias("daily_trend_up")
                ]
            )

        left = df.with_columns(pl.col("ts").dt.date().alias("trade_date"))
        out = left.join(daily_ctx.drop("ts"), on="trade_date", how="left")

        return out
