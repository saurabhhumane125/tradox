import asyncio
import json

from app.core.logger import setup_logger
from app.data_engine.broker.upstox_auth import upstox_auth
from app.live_engine.config import get_live_config
from app.live_engine.storage import live_storage
from app.live_engine.upstox_client import upstox_client

logger = setup_logger(__name__)


class PositionSync:
    """Syncs live broker positions + orders into local DB."""

    def __init__(self):
        self.cfg = get_live_config()
        self._running = False

    async def sync_positions(self) -> dict:
        if not upstox_auth.is_token_valid():
            return {"status": "skipped", "reason": "no token"}

        resp = await upstox_client.get_positions()
        if resp.get("status") != "ok":
            return {"status": "error", "detail": resp.get("detail")}

        broker_positions = resp.get("data", {}).get("data", []) or []
        conn = live_storage.get_conn()

        broker_symbols = set()
        for p in broker_positions:
            symbol = p.get("tradingsymbol") or p.get("trading_symbol") or ""
            qty = int(p.get("quantity") or p.get("net_quantity") or 0)
            avg = float(p.get("average_price") or p.get("buy_avg_price") or 0)
            if not symbol or qty == 0:
                continue
            broker_symbols.add(symbol.upper())
            conn.execute(
                """INSERT INTO live_positions
                   (ledger, symbol, qty, avg_price, broker_snapshot, updated_at)
                   VALUES ('live', ?, ?, ?, ?, datetime('now'))
                   ON CONFLICT(ledger, symbol) DO UPDATE SET
                     qty=excluded.qty, avg_price=excluded.avg_price,
                     broker_snapshot=excluded.broker_snapshot,
                     updated_at=datetime('now')""",
                (symbol.upper(), qty, avg, json.dumps(p, default=str)),
            )

        # Remove positions no longer on broker
        rows = conn.execute(
            "SELECT symbol FROM live_positions WHERE ledger='live'"
        ).fetchall()
        for r in rows:
            if r["symbol"] not in broker_symbols:
                conn.execute(
                    "DELETE FROM live_positions WHERE ledger='live' AND symbol=?",
                    (r["symbol"],),
                )

        conn.execute(
            "INSERT INTO reconcile_log (kind, diff_json, notes) VALUES (?,?,?)",
            (
                "positions",
                json.dumps(list(broker_symbols)),
                f"synced {len(broker_symbols)} positions",
            ),
        )
        conn.commit()
        conn.close()
        return {"status": "ok", "synced": len(broker_symbols)}

    async def sync_orders(self) -> dict:
        if not upstox_auth.is_token_valid():
            return {"status": "skipped", "reason": "no token"}

        resp = await upstox_client.get_order_book()
        if resp.get("status") != "ok":
            return {"status": "error", "detail": resp.get("detail")}

        orders = resp.get("data", {}).get("data", []) or []
        conn = live_storage.get_conn()
        updated = 0

        for o in orders:
            bid = o.get("order_id")
            status = str(o.get("status") or "").upper()
            filled = int(o.get("filled_quantity") or 0)
            avg = float(o.get("average_price") or 0)
            if not bid:
                continue
            cur = conn.execute(
                "UPDATE live_orders SET status=?, filled_qty=?, avg_fill_price=?, updated_at=datetime('now') WHERE broker_order_id=?",
                (status, filled, avg, bid),
            )
            updated += cur.rowcount

        conn.execute(
            "INSERT INTO reconcile_log (kind, notes) VALUES (?, ?)",
            ("orders", f"updated {updated} orders from {len(orders)} book entries"),
        )
        conn.commit()
        conn.close()
        return {"status": "ok", "updated": updated, "book_size": len(orders)}

    async def _loop_positions(self):
        interval = self.cfg.positions_sync_interval()
        while self._running:
            try:
                await self.sync_positions()
            except Exception as e:
                logger.error(f"position sync error: {e}")
            await asyncio.sleep(interval)

    async def _loop_orders(self):
        interval = self.cfg.orders_sync_interval()
        while self._running:
            try:
                await self.sync_orders()
            except Exception as e:
                logger.error(f"order sync error: {e}")
            await asyncio.sleep(interval)

    def start(self):
        if self._running:
            return
        self._running = True
        asyncio.create_task(self._loop_positions())
        asyncio.create_task(self._loop_orders())
        logger.info("Live position + order sync started")

    def stop(self):
        self._running = False


position_sync = PositionSync()
