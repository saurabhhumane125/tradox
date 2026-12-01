import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.data_engine.broker.upstox_auth import upstox_auth
from app.data_engine.broker.upstox_historical import upstox_historical
from app.data_engine.pipeline.universe_loader import universe_loader
from app.data_engine.storage.sqlite_handler import SQLiteHandler
from app.feature_engine.services.live_feature_service import live_feature_service


async def main(symbol: str = "RELIANCE"):
    symbol = symbol.strip().upper()
    upstox_auth.load_token_from_cache()
    print("token_valid", upstox_auth.is_token_valid())
    if not upstox_auth.is_token_valid():
        print("Re-auth: http://127.0.0.1:8000/auth/upstox/login")
        return

    await universe_loader.load_instruments()
    print("universe", len(universe_loader.get_symbols() or []))

    key = universe_loader.get_instrument_key(symbol)
    print("key", key)
    if not key:
        print("FAIL: no instrument key — check stocks.yaml / instruments cache")
        return

    n = await upstox_historical.download_daily_history(symbol, key)
    print("upserted", n)

    await live_feature_service.build_historical(symbol, "day")
    await live_feature_service.build_live(symbol, "day")

    db = SQLiteHandler()
    df = await db.get_daily_candles(symbol, 5)
    print(df.tail(5))


if __name__ == "__main__":
    sym = sys.argv[1] if len(sys.argv) > 1 else "RELIANCE"
    asyncio.run(main(sym))
