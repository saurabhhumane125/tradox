import asyncio

from app.live_engine.config import get_live_config
from app.live_engine.storage import live_storage
from app.live_engine.token_manager import token_manager
from app.live_engine.upstox_client import upstox_client


async def main():
    cfg = get_live_config()
    print(f"Live enabled: {cfg.enabled()}")
    print(f"Dry run: {cfg.dry_run()}")
    print(f"Execution mode: {cfg.execution_mode()}")
    print(f"Max live capital: ₹{cfg.max_live_capital()}")
    print(f"Max order value: ₹{cfg.max_order_value()}")

    # DB check
    conn = live_storage.get_conn()
    tables = conn.execute(
        "SELECT name FROM sqlite_master WHERE type='table'"
    ).fetchall()
    print(f"Tables: {[t['name'] for t in tables]}")
    conn.close()

    # Token status
    print(f"\nToken status: {token_manager.status()}")

    # Try broker call ONLY if valid + not blocked
    if token_manager.is_valid():
        print("\nFetching live funds (real API)...")
        res = await upstox_client.get_funds()
        print("Funds response:", res.get("status"))
        if res.get("status") == "ok":
            data = res["data"]
            equity = data.get("data", {}).get("equity", {})
            print(f"Available margin: ₹{equity.get('available_margin', 'n/a')}")
    else:
        print("Token invalid — skip broker call")


asyncio.run(main())
