import polars as pl

from app.core.config import get_stocks_config
from app.feature_engine.base import BaseFeatureCalculator


class StockIdentityCalculator(BaseFeatureCalculator):
    name = "stock_identity"

    def __init__(self):
        stocks_cfg = get_stocks_config()
        stocks = stocks_cfg["universe"]["stocks"]

        self.stock_id_map = {
            str(s["symbol"]).strip().upper(): idx
            for idx, s in enumerate(stocks, start=1)
        }

        sectors = []
        for s in stocks:
            sector = str(s.get("sector", "UNKNOWN")).strip().upper()
            if sector not in sectors:
                sectors.append(sector)

        self.sector_id_map = {
            sector: idx for idx, sector in enumerate(sectors, start=1)
        }

        market_caps = []
        for s in stocks:
            mc = str(s.get("market_cap", "unknown")).strip().lower()
            if mc not in market_caps:
                market_caps.append(mc)

        self.market_cap_id_map = {
            mc: idx for idx, mc in enumerate(market_caps, start=1)
        }

        self.meta_map = {
            str(s["symbol"]).strip().upper(): {
                "sector": str(s.get("sector", "UNKNOWN")).strip().upper(),
                "market_cap": str(s.get("market_cap", "unknown")).strip().lower(),
            }
            for s in stocks
        }

    def compute(self, df: pl.DataFrame) -> pl.DataFrame:
        if "symbol" not in df.columns or df.height == 0:
            return df

        symbol = str(df["symbol"][0]).strip().upper()
        meta = self.meta_map.get(symbol, {"sector": "UNKNOWN", "market_cap": "unknown"})
        sector = meta["sector"]
        market_cap = meta["market_cap"]

        return df.with_columns(
            [
                pl.lit(self.stock_id_map.get(symbol, 0)).alias("stock_id"),
                pl.lit(sector).alias("sector"),
                pl.lit(self.sector_id_map.get(sector, 0)).alias("sector_id"),
                pl.lit(market_cap).alias("market_cap"),
                pl.lit(self.market_cap_id_map.get(market_cap, 0)).alias(
                    "market_cap_id"
                ),
            ]
        )
