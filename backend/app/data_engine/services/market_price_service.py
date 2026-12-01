# backend/app/data_engine/services/market_price_service.py
"""EOD vs LTP display price — does not alter feature/EOD truth."""

from __future__ import annotations

from datetime import date
from typing import Any

from app.core.config import load_yaml_config
from app.core.logger import setup_logger
from app.data_engine.broker.upstox_quote import upstox_quote
from app.data_engine.storage.sqlite_handler import SQLiteHandler
from app.feature_engine.feature_store import feature_store

logger = setup_logger(__name__)


class MarketPriceService:
    def __init__(self):
        self.db = SQLiteHandler()
        self._load_cfg()

    def _load_cfg(self) -> None:
        mode = "auto"
        try:
            cfg = load_yaml_config("data_config.yaml")
            mode = str(cfg.get("price", {}).get("display_mode", "auto")).lower()
        except Exception:
            try:
                cfg = load_yaml_config("api_config.yaml")
                mode = str(cfg.get("price", {}).get("display_mode", "auto")).lower()
            except Exception:
                mode = "auto"
        if mode not in ("eod", "ltp", "auto"):
            mode = "auto"
        self.display_mode = mode

    async def get_eod(self, symbol: str) -> dict[str, Any]:
        symbol = symbol.strip().upper()
        result: dict[str, Any] = {
            "symbol": symbol,
            "eod_price": None,
            "asof_date": None,
            "ok": False,
        }
        # Prefer feature store (what models use)
        try:
            df = feature_store.get_latest(symbol, "day", rows=1)
            if not df.is_empty() and "close" in df.columns:
                row = df.to_dicts()[0]
                result["eod_price"] = float(row["close"])
                for dc in ("date", "ts", "datetime"):
                    if dc in row and row[dc] is not None:
                        result["asof_date"] = str(row[dc])[:10]
                        break
                result["ok"] = True
                return result
        except Exception as e:
            logger.debug(f"eod features {symbol}: {e}")

        try:
            df = await self.db.get_daily_candles(symbol, days=5)
            if not df.is_empty():
                df = df.sort("date")
                row = df.tail(1).to_dicts()[0]
                result["eod_price"] = float(row["close"])
                result["asof_date"] = str(row.get("date", ""))[:10]
                result["ok"] = True
        except Exception as e:
            logger.debug(f"eod sqlite {symbol}: {e}")
        return result

    async def get_ltp(self, symbol: str) -> dict:
        from app.data_engine.broker.upstox_auth import upstox_auth
        from app.data_engine.pipeline.universe_loader import universe_loader

        upstox_auth.load_token_from_cache()
        if not universe_loader.get_instrument_key(symbol.strip().upper()):
            if not universe_loader.get_symbols():
                try:
                    await universe_loader.load_instruments()
                except Exception as e:
                    logger.debug(f"universe load for LTP: {e}")
        return await upstox_quote.get_ltp(symbol)

    async def get_display_price(self, symbol: str) -> dict[str, Any]:
        symbol = symbol.strip().upper()
        self._load_cfg()
        eod = await self.get_eod(symbol)
        ltp = await self.get_ltp(symbol)

        out: dict[str, Any] = {
            "symbol": symbol,
            "display_price": eod.get("eod_price"),
            "current_price": eod.get("eod_price"),
            "eod_price": eod.get("eod_price"),
            "previous_close": ltp.get("cp") if ltp.get("ok") else eod.get("eod_price"),
            "last_price": ltp.get("last_price") if ltp.get("ok") else None,
            "price_source": "EOD",
            "asof_date": eod.get("asof_date"),
            "ltp_ok": bool(ltp.get("ok")),
            "volume": ltp.get("volume"),
            "ltq": ltp.get("ltq"),
            "instrument_key": ltp.get("instrument_key"),
        }

        use_ltp = False
        if (
            self.display_mode == "ltp"
            and ltp.get("ok")
            and ltp.get("last_price") is not None
        ):
            use_ltp = True
        elif (
            self.display_mode == "auto"
            and ltp.get("ok")
            and ltp.get("last_price") is not None
        ):
            use_ltp = True
        # mode eod → never LTP for display

        if use_ltp:
            lp = float(ltp["last_price"])
            out["display_price"] = lp
            out["last_price"] = lp
            out["price_source"] = "LTP"
            out["asof_date"] = date.today().isoformat()
            if ltp.get("cp") is not None:
                out["previous_close"] = float(ltp["cp"])
        else:
            out["price_source"] = "EOD"
            if not out["display_price"] and ltp.get("ok") and ltp.get("last_price"):
                # last resort only if no EOD
                out["display_price"] = float(ltp["last_price"])
                out["price_source"] = "LTP"
                out["asof_date"] = date.today().isoformat()

        # model current stays EOD when available
        if eod.get("eod_price") is not None:
            out["current_price"] = eod["eod_price"]
            out["model_price"] = eod["eod_price"]
        else:
            out["current_price"] = out["display_price"]
            out["model_price"] = out["display_price"]

        return out


market_price_service = MarketPriceService()
