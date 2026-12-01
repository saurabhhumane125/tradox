# backend/app/feature_engine/features/alternative_data.py
"""
Enriches feature dataframes with alternative data columns:
- promoter_buy_score, insider_confidence, cluster_size
- macro_bias_score, macro_regime (categorical)
"""

import polars as pl

from app.core.logger import setup_logger
from app.data_engine.alternative.global_macro import global_macro
from app.data_engine.alternative.insider_trades import insider_scraper

logger = setup_logger(__name__)


class AlternativeDataEnricher:
    def enrich_polars(self, df: pl.DataFrame, symbol: str) -> pl.DataFrame:
        if df.is_empty():
            return df

        try:
            insider = insider_scraper.get_symbol_signal(symbol, lookback_days=30)
            macro = global_macro.get_latest_regime()

            df = df.with_columns(
                [
                    pl.lit(float(insider.get("promoter_buy_score", 0.0))).alias(
                        "promoter_buy_score"
                    ),
                    pl.lit(float(insider.get("insider_confidence", 0.0))).alias(
                        "insider_confidence"
                    ),
                    pl.lit(int(insider.get("cluster_size", 0))).alias(
                        "insider_cluster_size"
                    ),
                    pl.lit(float(macro.get("macro_bias_score", 0.0))).alias(
                        "macro_bias_score"
                    ),
                ]
            )
        except Exception as e:
            logger.debug(f"Alt-data enrichment skip {symbol}: {e}")
            df = df.with_columns(
                [
                    pl.lit(0.0).alias("promoter_buy_score"),
                    pl.lit(0.0).alias("insider_confidence"),
                    pl.lit(0).alias("insider_cluster_size"),
                    pl.lit(0.0).alias("macro_bias_score"),
                ]
            )

        return df


alternative_enricher = AlternativeDataEnricher()
