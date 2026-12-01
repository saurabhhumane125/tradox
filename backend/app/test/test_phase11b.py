import asyncio

from app.live_engine.order_placer import live_order_placer
from app.live_engine.preflight import live_preflight


async def main():
    # 1. Preflight while live disabled
    ok, msg, ctx = live_preflight.evaluate(
        symbol="RELIANCE",
        side="BUY",
        quantity=1,
        price=1300,
    )
    print(f"Preflight (live off): {ok} · {msg}")

    # 2. Try dry-run place order (still blocked because live disabled)
    r = await live_order_placer.place(
        ledger="manual",
        symbol="RELIANCE",
        side="BUY",
        quantity=1,
        order_type="MARKET",
        stop_loss=1250,
        target_price=1340,
    )
    print(f"Order attempt (live off): {r['status']} · {r.get('reason')}")


asyncio.run(main())
