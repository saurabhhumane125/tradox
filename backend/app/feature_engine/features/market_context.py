import polars as pl

from app.core.config import get_stocks_config
from app.feature_engine.feature_store import feature_store


class MarketContextFeatureService:
    """
    Live market breadth and sector breadth from latest cached features.
    Uses current tracked universe only.
    """

    def __init__(self):
        stocks = get_stocks_config()["universe"]["stocks"]
        self.sector_map = {
            str(s["symbol"]).strip().upper(): str(s.get("sector", "UNKNOWN"))
            .strip()
            .upper()
            for s in stocks
        }
        self.symbols = list(self.sector_map.keys())

    def enrich(self, symbol: str, timeframe: str, df: pl.DataFrame) -> pl.DataFrame:
        if df.is_empty():
            return df

        up_count = 0
        total_count = 0
        sector_up = 0
        sector_total = 0

        target_sector = self.sector_map.get(symbol.strip().upper(), "UNKNOWN")

        for sym in self.symbols:
            peer = feature_store.get_latest(sym, timeframe, rows=1)
            if peer.is_empty():
                continue
            if not all(c in peer.columns for c in ["close", "open"]):
                continue

            total_count += 1
            if float(peer["close"][0]) > float(peer["open"][0]):
                up_count += 1

            if self.sector_map.get(sym) == target_sector:
                sector_total += 1
                if float(peer["close"][0]) > float(peer["open"][0]):
                    sector_up += 1

        market_breadth = (up_count / total_count) if total_count else None
        sector_breadth = (sector_up / sector_total) if sector_total else None

        return df.with_columns(
            [
                pl.lit(market_breadth).alias("market_breadth"),
                pl.lit(sector_breadth).alias("sector_breadth"),
                pl.lit(total_count).alias("market_breadth_universe_count"),
                pl.lit(sector_total).alias("sector_peer_count"),
            ]
        )
