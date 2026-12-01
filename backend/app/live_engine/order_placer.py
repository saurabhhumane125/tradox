import json
from datetime import datetime
from typing import Optional

from app.core.logger import setup_logger
from app.data_engine.pipeline.universe_loader import universe_loader
from app.live_engine.config import get_live_config
from app.live_engine.idempotency import idempotency_mgr
from app.live_engine.preflight import live_preflight
from app.live_engine.storage import live_storage
from app.live_engine.upstox_client import upstox_client

logger = setup_logger(__name__)


class LiveOrderPlacer:
    """
    Handles real order placement with:
    - Idempotency
    - Preflight safety
    - Broker SL as separate trigger order
    - Dry-run simulation
    """

    def __init__(self):
        self.cfg = get_live_config()

    def _log_order(self, record: dict):
        conn = live_storage.get_conn()
        conn.execute(
            """INSERT OR REPLACE INTO live_orders
               (idempotency_key, broker_order_id, ledger, symbol, side,
                quantity, order_type, product, variety, price, trigger_price,
                status, filled_qty, avg_fill_price, stop_loss, target_price,
                dry_run, request_json, response_json, error, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,datetime('now'))""",
            (
                record["idempotency_key"],
                record.get("broker_order_id"),
                record["ledger"],
                record["symbol"],
                record["side"],
                record["quantity"],
                record["order_type"],
                record.get("product"),
                record.get("variety"),
                record.get("price"),
                record.get("trigger_price"),
                record["status"],
                record.get("filled_qty", 0),
                record.get("avg_fill_price"),
                record.get("stop_loss"),
                record.get("target_price"),
                int(record.get("dry_run", 0)),
                json.dumps(record.get("request", {}), default=str),
                json.dumps(record.get("response", {}), default=str),
                record.get("error"),
                record.get("created_at", datetime.now().isoformat()),
            ),
        )
        conn.commit()
        conn.close()

    def _build_payload(
        self,
        symbol: str,
        side: str,
        quantity: int,
        order_type: str,
        price: Optional[float] = None,
        trigger_price: Optional[float] = None,
    ) -> Optional[dict]:
        instrument_key = universe_loader.get_instrument_key(symbol)
        if not instrument_key:
            return None

        payload = {
            "instrument_token": instrument_key,
            "quantity": int(quantity),
            "transaction_type": side.upper(),
            "order_type": order_type.upper(),
            "product": self.cfg.default_product(),
            "validity": "DAY",
            "disclosed_quantity": 0,
            "is_amo": False,
        }
        if price is not None and price > 0:
            payload["price"] = float(price)
        else:
            payload["price"] = 0
        if trigger_price is not None and trigger_price > 0:
            payload["trigger_price"] = float(trigger_price)
        else:
            payload["trigger_price"] = 0

        return payload

    async def _place_broker_sl(
        self,
        symbol: str,
        side: str,
        quantity: int,
        stop_loss: float,
        ledger: str,
    ) -> dict:
        """Place SL-M trigger order as opposite side."""
        opposite = "SELL" if side.upper() == "BUY" else "BUY"

        payload = self._build_payload(
            symbol=symbol,
            side=opposite,
            quantity=quantity,
            order_type="SL-M",
            trigger_price=stop_loss,
        )
        if not payload:
            return {"status": "error", "error": "no instrument key"}

        key = idempotency_mgr.make_key(
            ledger + ":SL", symbol, opposite, quantity, "SL-M", stop_loss
        )
        existing = idempotency_mgr.already_placed(key)
        if existing:
            return {"status": "duplicate", "record": existing}

        if self.cfg.dry_run():
            record = {
                "idempotency_key": key,
                "ledger": ledger + ":SL",
                "symbol": symbol,
                "side": opposite,
                "quantity": quantity,
                "order_type": "SL-M",
                "product": payload["product"],
                "variety": self.cfg.default_variety(),
                "trigger_price": stop_loss,
                "status": "DRY_RUN",
                "dry_run": 1,
                "request": payload,
            }
            self._log_order(record)
            return {"status": "dry_run", "record": record}

        resp = await upstox_client.place_order(payload)
        broker_order_id = None
        status = "SENT"
        error = None

        if resp.get("status") == "ok":
            broker_order_id = resp.get("data", {}).get("data", {}).get("order_id")
            status = "ACCEPTED"
        else:
            status = "FAILED"
            error = resp.get("detail")

        record = {
            "idempotency_key": key,
            "broker_order_id": broker_order_id,
            "ledger": ledger + ":SL",
            "symbol": symbol,
            "side": opposite,
            "quantity": quantity,
            "order_type": "SL-M",
            "product": payload["product"],
            "variety": self.cfg.default_variety(),
            "trigger_price": stop_loss,
            "status": status,
            "dry_run": 0,
            "request": payload,
            "response": resp,
            "error": error,
        }
        self._log_order(record)
        return {
            "status": status.lower(),
            "broker_order_id": broker_order_id,
            "record": record,
        }

    async def place(
        self,
        ledger: str,
        symbol: str,
        side: str,
        quantity: int,
        order_type: str = "MARKET",
        price: Optional[float] = None,
        stop_loss: Optional[float] = None,
        target_price: Optional[float] = None,
        confirmed_by_user: bool = False,
    ) -> dict:
        symbol = symbol.upper()
        side = side.upper()
        order_type = order_type.upper()

        # Preflight
        approx_price = price if price else 0
        if approx_price <= 0:
            # fetch last known price via feature store
            from app.feature_engine.feature_store import feature_store

            df = feature_store.get_latest(symbol, "day", rows=1)
            if not df.is_empty() and "close" in df.columns:
                approx_price = float(df["close"][0])

        ok, msg, ctx = live_preflight.evaluate(
            symbol=symbol,
            side=side,
            quantity=quantity,
            price=approx_price,
            confirmed_by_user=confirmed_by_user,
        )
        if not ok:
            return {
                "status": "rejected",
                "reason": msg,
                "requires_confirmation": ctx.get("requires_confirmation", False),
                "ctx": ctx,
            }

        # Build payload
        payload = self._build_payload(
            symbol=symbol,
            side=side,
            quantity=quantity,
            order_type=order_type,
            price=price,
        )
        if not payload:
            return {"status": "rejected", "reason": "instrument mapping missing"}

        # Idempotency
        key = idempotency_mgr.make_key(
            ledger, symbol, side, quantity, order_type, price
        )
        existing = idempotency_mgr.already_placed(key)
        if existing:
            return {"status": "duplicate", "existing": dict(existing)}

        # Dry-run path
        if self.cfg.dry_run():
            record = {
                "idempotency_key": key,
                "ledger": ledger,
                "symbol": symbol,
                "side": side,
                "quantity": quantity,
                "order_type": order_type,
                "product": payload["product"],
                "variety": self.cfg.default_variety(),
                "price": price,
                "trigger_price": 0,
                "status": "DRY_RUN",
                "dry_run": 1,
                "stop_loss": stop_loss,
                "target_price": target_price,
                "request": payload,
            }
            self._log_order(record)

            sl_result = None
            if stop_loss and side == "BUY":
                sl_result = await self._place_broker_sl(
                    symbol, side, quantity, stop_loss, ledger
                )

            return {
                "status": "dry_run",
                "order": record,
                "broker_sl": sl_result,
            }

        # LIVE path
        resp = await upstox_client.place_order(payload)
        broker_order_id = None
        status = "SENT"
        error = None

        if resp.get("status") == "ok":
            broker_order_id = resp.get("data", {}).get("data", {}).get("order_id")
            status = "ACCEPTED"
        else:
            status = "FAILED"
            error = resp.get("detail")

        record = {
            "idempotency_key": key,
            "broker_order_id": broker_order_id,
            "ledger": ledger,
            "symbol": symbol,
            "side": side,
            "quantity": quantity,
            "order_type": order_type,
            "product": payload["product"],
            "variety": self.cfg.default_variety(),
            "price": price,
            "trigger_price": 0,
            "status": status,
            "dry_run": 0,
            "stop_loss": stop_loss,
            "target_price": target_price,
            "request": payload,
            "response": resp,
            "error": error,
        }
        self._log_order(record)

        sl_result = None
        if status == "ACCEPTED" and stop_loss and side == "BUY":
            sl_result = await self._place_broker_sl(
                symbol, side, quantity, stop_loss, ledger
            )

        return {
            "status": status.lower(),
            "broker_order_id": broker_order_id,
            "order": record,
            "broker_sl": sl_result,
            "error": error,
        }

    async def cancel(self, broker_order_id: str) -> dict:
        if self.cfg.dry_run():
            return {"status": "dry_run"}
        return await upstox_client.cancel_order(broker_order_id)

    async def modify(self, payload: dict) -> dict:
        if self.cfg.dry_run():
            return {"status": "dry_run"}
        return await upstox_client.modify_order(payload)


live_order_placer = LiveOrderPlacer()
