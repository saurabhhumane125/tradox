import asyncio

from app.prediction_engine.aggregator import prediction_aggregator
from app.prediction_engine.prediction_store import prediction_store


async def main():
    result = await prediction_aggregator.predict("RELIANCE", "day")
    for k, v in result.items():
        print(f"  {k}: {v}")

    print("\nHistory (last 3):")
    history = prediction_store.get_history("RELIANCE", "day", 3)
    for h in history:
        print(h)

    print("\nScreener (BUY signals):")
    signals = prediction_store.get_recent_signals(10)
    print(f"  Found: {len(signals)} signals")


if __name__ == "__main__":
    asyncio.run(main())
