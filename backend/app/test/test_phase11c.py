import asyncio

from app.live_engine.broker_reconcile import broker_reconciler
from app.live_engine.failure_handler import failure_handler
from app.live_engine.position_sync import position_sync


async def main():
    print("Probe broker:", await failure_handler.probe())
    print("Sync positions:", await position_sync.sync_positions())
    print("Sync orders:", await position_sync.sync_orders())
    print("Reconcile:", broker_reconciler.diff())


asyncio.run(main())
