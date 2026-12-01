import asyncio

from app.backtest_engine.engine import BacktestEngine
from app.data_engine.storage.sqlite_handler import SQLiteHandler


async def main():
    db = SQLiteHandler()
    df = await db.get_daily_candles("RELIANCE", 400)

    engine = BacktestEngine()
    result = await engine.run_symbol("RELIANCE", "day", df)

    print(result["summary"])
    print("trades:", len(result["trades"]))


if __name__ == "__main__":
    asyncio.run(main())
