# backend/app/data_engine/pipeline/universe_loader.py

import json
from pathlib import Path
from typing import Optional

import httpx

from app.core.config import get_settings, get_stocks_config
from app.core.logger import setup_logger
from app.data_engine.storage.sqlite_handler import SQLiteHandler

logger = setup_logger(__name__)


class UniverseLoader:
    # Exchange renames of the same ISIN, not the separate TMCV demerger listing.
    # NSE CML70875 (2025-10-16); Eternal formerly Zomato (INE758T01015).
    SYMBOL_RENAMES = {
        "TATAMOTORS": ("TMPV", "NSE_EQ|INE155A01022"),
        "ZOMATO": ("ETERNAL", "NSE_EQ|INE758T01015"),
    }
    INSTRUMENT_URL = (
        "https://assets.upstox.com/market-quote/instruments/exchange/NSE.json.gz"
    )

    def __init__(self):
        self.settings = get_settings()
        self.stocks_config = get_stocks_config()
        self.db = SQLiteHandler()
        self._instrument_map: dict[str, str] = {}

    def get_stock_list(self) -> list[dict]:
        return [{**stock, "broker_symbol": self.SYMBOL_RENAMES.get(
            str(stock["symbol"]).strip().upper(), (stock["symbol"], None)
        )[0]} for stock in self.stocks_config["universe"]["stocks"]]

    def get_symbols(self) -> list[str]:
        return [str(s["symbol"]).strip().upper() for s in self.get_stock_list()]

    def get_stock_info(self, symbol: str) -> Optional[dict]:
        symbol = symbol.strip().upper()
        for stock in self.get_stock_list():
            if str(stock["symbol"]).strip().upper() == symbol:
                return stock
        return None

    async def load_instruments(self) -> bool:
        cache_path = Path(self.settings.data_cache_path) / "instruments.json"

        try:
            logger.info("Downloading NSE instrument master...")
            async with httpx.AsyncClient(timeout=60.0) as client:
                response = await client.get(self.INSTRUMENT_URL)
                response.raise_for_status()

            import gzip
            import io

            with gzip.open(io.BytesIO(response.content), "rt", encoding="utf-8") as f:
                instruments = json.loads(f.read())

            cache_path.parent.mkdir(parents=True, exist_ok=True)
            with open(cache_path, "w", encoding="utf-8") as f:
                json.dump(instruments, f)

            logger.info(f"Downloaded {len(instruments)} instruments")
            await self._map_symbols(instruments)
            return True

        except Exception as e:
            logger.error(f"Instrument download failed: {e}")
            if cache_path.exists():
                logger.info("Loading instruments from cache...")
                with open(cache_path, "r", encoding="utf-8") as f:
                    instruments = json.load(f)
                await self._map_symbols(instruments)
                return True
            logger.error("No cache available. Cannot map instruments.")
            return False

    async def _map_symbols(self, instruments: list[dict]):
        """
        Map trading symbols to Upstox instrument keys.
        Priority:
          1. segment=NSE_EQ + instrument_type=EQ  (ideal)
          2. segment=NSE_EQ + any type             (fallback)
          3. any segment containing NSE            (last resort)
        First valid match per priority wins.
        """
        our_symbols = set(self.get_symbols())
        renamed = {current: (legacy, key) for legacy, (current, key) in self.SYMBOL_RENAMES.items()}
        best: dict[str, dict] = {}
        priority: dict[str, int] = {}

        for inst in instruments:
            raw_symbol = str(inst.get("trading_symbol", "")).strip().upper()
            segment = str(inst.get("segment", "")).strip().upper()
            itype = str(inst.get("instrument_type", "")).strip().upper()
            key = str(inst.get("instrument_key", "")).strip()

            # Only accept a rename when the broker master confirms the same
            # expected security identifier. Keep logical symbols stable in DBs.
            if raw_symbol in renamed:
                legacy, expected_key = renamed[raw_symbol]
                if key == expected_key:
                    raw_symbol = legacy

            if not raw_symbol or not key:
                continue
            if raw_symbol not in our_symbols:
                continue

            current_priority = priority.get(raw_symbol, 99)

            if segment == "NSE_EQ" and itype in {"EQ", "EQUITY", ""}:
                p = 1
            elif segment == "NSE_EQ":
                p = 2
            elif "NSE" in segment:
                p = 3
            else:
                continue

            if p < current_priority:
                best[raw_symbol] = inst
                priority[raw_symbol] = p

        # Persist mapped results
        mapped = 0
        for symbol, inst in best.items():
            key = str(inst.get("instrument_key", "")).strip()
            segment = str(inst.get("segment", "")).strip()

            self._instrument_map[symbol] = key

            await self.db.upsert_instrument(
                instrument_key=key,
                symbol=symbol,
                exchange=segment,
                name=str(inst.get("name", "")),
                lot_size=int(inst.get("lot_size", 1) or 1),
                tick_size=float(inst.get("tick_size", 0.05) or 0.05),
            )
            mapped += 1

        logger.info(f"Mapped {mapped}/{len(our_symbols)} symbols")

        unmapped = our_symbols - set(self._instrument_map.keys())
        if unmapped:
            logger.warning(f"Unmapped symbols: {unmapped}")

    def get_instrument_key(self, symbol: str) -> Optional[str]:
        return self._instrument_map.get(str(symbol).strip().upper())

    def get_all_instrument_keys(self) -> list[str]:
        return list(self._instrument_map.values())

    async def reload(self) -> bool:
        """Force reload instruments from Upstox."""
        self._instrument_map.clear()
        cache_path = Path(self.settings.data_cache_path) / "instruments.json"
        if cache_path.exists():
            cache_path.unlink()
        return await self.load_instruments()


# Singleton
universe_loader = UniverseLoader()
