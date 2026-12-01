import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.data_engine.broker.upstox_auth import upstox_auth
from app.data_engine.broker.upstox_historical import upstox_historical
from app.data_engine.pipeline.universe_loader import universe_loader


async def main() -> None:
    upstox_auth.load_token_from_cache()
    await universe_loader.load_instruments()
    key = universe_loader.get_instrument_key("RELIANCE")
    print("key", key)
    if not key:
        print("FAIL: no instrument key")
        return

    raw = await upstox_historical._fetch_raw(
        str(key), "day", "2026-08-20", "2026-08-31"
    )
    print("n", len(raw or []))
    rows = sorted(raw or [], key=lambda x: str(x.get("date", "")))
    for r in rows[-10:]:
        print(r)


if __name__ == "__main__":
    asyncio.run(main())
