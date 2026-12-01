from app.core.logger import setup_logger
from app.data_engine.storage.sector_store import sector_store

logger = setup_logger(__name__)

# NSE sector index → our internal sector name mapping
INDEX_TO_SECTOR = {
    "NIFTY BANK": "Banking",
    "NIFTY IT": "IT",
    "NIFTY PHARMA": "Pharma",
    "NIFTY AUTO": "Auto",
    "NIFTY FMCG": "FMCG",
    "NIFTY METAL": "Metal",
    "NIFTY REALTY": "Realty",
    "NIFTY FIN SERVICE": "NBFC",
    "NIFTY ENERGY": "Energy",
    "NIFTY MEDIA": "Media",
    "NIFTY PSU BANK": "Banking",
    "NIFTY PVT BANK": "Banking",
    "NIFTY CONSUMER DURABLES": "Consumer",
    "NIFTY HEALTHCARE INDEX": "Healthcare",
    "NIFTY INFRA": "Infrastructure",
}


class SectorRotation:
    def latest_ranking(self) -> list[dict]:
        return sector_store.get_latest()

    def sector_score(self, sector: str) -> float:
        """
        Returns rank_score for sector (higher = stronger).
        Normalized -1 to +1 based on ranking position.
        """
        rows = sector_store.get_latest()
        if not rows:
            return 0.0
        sectors = [r["sector"] for r in rows]
        if sector not in sectors:
            return 0.0
        idx = sectors.index(sector)  # 0 = strongest
        n = len(sectors)
        # top → +1, bottom → -1
        return round(1.0 - (2.0 * idx / max(n - 1, 1)), 3)

    def top_bottom(self, top_n: int = 3, bottom_n: int = 3) -> dict:
        rows = sector_store.get_latest()
        return {
            "top": [r["sector"] for r in rows[:top_n]],
            "bottom": [r["sector"] for r in rows[-bottom_n:]]
            if len(rows) >= bottom_n
            else [],
        }


sector_rotation = SectorRotation()
