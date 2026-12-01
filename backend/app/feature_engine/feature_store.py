# backend/app/feature_engine/feature_store.py

from pathlib import Path

import polars as pl

from app.core.config import load_yaml_config
from app.core.logger import setup_logger

logger = setup_logger(__name__)


class FeatureStore:
    """
    Historical store: Parquet
    Live store      : in-memory latest rows (auto-reloads if parquet on disk is newer)
    """

    def __init__(self):
        self.config = load_yaml_config("feature_config.yaml")
        store_cfg = self.config.get("store", {})
        self.parquet_dir = Path(
            store_cfg.get("parquet_dir", "D:/tradox/data/processed/features")
        )
        self.latest_rows_memory = int(store_cfg.get("latest_rows_memory", 200))
        self.parquet_dir.mkdir(parents=True, exist_ok=True)
        self.processed_dir = self.parquet_dir  # alias for backward compatibility
        self._latest_cache: dict[tuple[str, str], pl.DataFrame] = {}
        self._cache_mtime: dict[tuple[str, str], float] = {}

    def _normalize_key(self, symbol: str, timeframe: str) -> tuple[str, str]:
        return symbol.strip().upper(), timeframe.strip()

    def _file_path(self, symbol: str, timeframe: str) -> Path:
        s, tf = self._normalize_key(symbol, timeframe)
        return self.parquet_dir / f"{s}_{tf}_features.parquet"

    def save_historical(self, symbol: str, timeframe: str, df: pl.DataFrame) -> str:
        path = self._file_path(symbol, timeframe)
        df.write_parquet(path)
        logger.info(f"Feature parquet saved: {path}")
        self.set_latest(symbol, timeframe, df)
        return str(path)

    def load_historical(self, symbol: str, timeframe: str) -> pl.DataFrame:
        path = self._file_path(symbol, timeframe)
        if not path.exists():
            return pl.DataFrame()
        return pl.read_parquet(path)

    def append_historical(
        self, symbol: str, timeframe: str, df_new: pl.DataFrame
    ) -> str:
        if df_new.is_empty():
            return str(self._file_path(symbol, timeframe))

        existing = self.load_historical(symbol, timeframe)
        combined = (
            df_new
            if existing.is_empty()
            else pl.concat([existing, df_new], how="vertical_relaxed")
        )

        # dedupe on ts if available
        if "ts" in combined.columns:
            combined = combined.sort("ts").unique(subset=["ts"], keep="last")

        return self.save_historical(symbol, timeframe, combined)

    def set_latest(self, symbol: str, timeframe: str, df: pl.DataFrame) -> None:
        key = self._normalize_key(symbol, timeframe)
        self._latest_cache[key] = df.tail(self.latest_rows_memory)
        path = self._file_path(symbol, timeframe)
        if path.exists():
            try:
                self._cache_mtime[key] = float(path.stat().st_mtime)
            except Exception:
                self._cache_mtime[key] = 0.0
        else:
            self._cache_mtime[key] = 0.0

    def get_latest(self, symbol: str, timeframe: str, rows: int = 1) -> pl.DataFrame:
        key = self._normalize_key(symbol, timeframe)
        path = self._file_path(symbol, timeframe)

        disk_mtime = 0.0
        if path.exists():
            try:
                disk_mtime = float(path.stat().st_mtime)
            except Exception:
                disk_mtime = 0.0

        cache_mtime = float(self._cache_mtime.get(key, 0.0) or 0.0)
        df = self._latest_cache.get(key, pl.DataFrame())

        # Auto-reload if in-memory cache empty OR parquet on disk is newer
        if df.is_empty() or (disk_mtime > 0 and disk_mtime > cache_mtime):
            hist = self.load_historical(symbol, timeframe)
            if not hist.is_empty():
                df = hist.tail(self.latest_rows_memory)
                self._latest_cache[key] = df
                self._cache_mtime[key] = disk_mtime
            else:
                df = pl.DataFrame()

        return df.tail(rows) if not df.is_empty() else pl.DataFrame()

    def status(self) -> dict:
        files = list(self.parquet_dir.glob("*_features.parquet"))
        return {
            "parquet_dir": str(self.parquet_dir),
            "parquet_files": len(files),
            "memory_cache_keys": len(self._latest_cache),
            "cached_keys": [f"{k[0]}:{k[1]}" for k in self._latest_cache.keys()],
        }


feature_store = FeatureStore()
