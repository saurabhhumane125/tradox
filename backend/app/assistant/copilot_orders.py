"""Short-lived, immutable paper-order reviews. The model cannot execute orders."""
import asyncio
import math
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

from pydantic import BaseModel, ConfigDict, Field
from typing import Literal
from app.assistant.copilot_intent import parse_order


class PaperOrderArgs(BaseModel):
    model_config = ConfigDict(extra="forbid")
    symbol: str = Field(pattern=r"^[A-Z0-9&_.-]{1,24}$")
    side: Literal["BUY", "SELL"]
    quantity: int = Field(strict=True, ge=1, le=9_007_199_254_740_991)


class PaperOrderRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    symbol: str | None = Field(default=None, pattern=r"^[A-Z0-9&_.-]{1,24}$")
    side: Literal["BUY", "SELL"] | None = None
    quantity: int | None = Field(default=None, strict=True, ge=1, le=9_007_199_254_740_991)


class OrderReviewError(ValueError):
    pass


class PaperGateway:
    """Reuse the existing engine owners; never create a broker or DB connection."""
    def quote(self, symbol):
        from app.paper_engine.order_manager import memory_buffer, feature_store
        candle = memory_buffer.get_current_candle(symbol, "1minute")
        if candle:
            return {"price": float(candle.close), "source": "Paper engine: buffered 1-minute candle",
                    "as_of": str(getattr(candle, "timestamp", getattr(candle, "ts", "unknown")))}
        frame = feature_store.get_latest(symbol, "day", rows=1)
        if not frame.is_empty() and "close" in frame.columns:
            row = frame.row(0, named=True)
            return {"price": float(row["close"]), "source": "Paper engine: stored daily feature (not live)",
                    "as_of": str(row.get("date", row.get("timestamp", row.get("ts", "unknown"))))}
        raise OrderReviewError("No paper-engine price is available. Refresh market data first.")

    def holding(self, symbol):
        from app.paper_engine.portfolio import portfolio_manager
        return int((portfolio_manager.get_position("manual", symbol) or {}).get("qty", 0))

    def estimate(self, side, quantity, price):
        from app.paper_engine.order_manager import execution_simulator, cost_simulator
        execution = execution_simulator.apply_slippage(side, price)
        return round(execution, 4), round(cost_simulator.calculate(side, execution * quantity), 2)

    def execute(self, payload):
        from app.paper_engine.order_manager import order_manager
        return order_manager.place_order(portfolio="manual", order_type="market",
                                        skip_market_hours=True, **payload)


class PaperOrderReviews:
    def __init__(self, gateway=None, clock=time.time):
        self.gateway = gateway or PaperGateway()
        self.clock = clock
        self.tickets = {}
        self.drafts = {}
        # All preparation/confirmation transitions are serialized off the event loop.
        self.worker = ThreadPoolExecutor(max_workers=1, thread_name_prefix="copilot-paper")

    async def prepare(self, session, args):
        return await asyncio.get_running_loop().run_in_executor(self.worker, self._prepare, session, args)

    async def active_reviews(self, session, ids):
        return await asyncio.get_running_loop().run_in_executor(self.worker, self._active_reviews, session, ids)

    def _active_reviews(self, session, ids):
        return [dict(self.tickets[ident]["review"]) for ident in ids
                if ident in self.tickets and self.tickets[ident]["session"] == session
                and self.tickets[ident]["state"] == "pending"
                and self.clock() - self.tickets[ident]["created"] <= 120]

    async def resolve_intent(self, session, message, selected, catalog):
        return await asyncio.get_running_loop().run_in_executor(self.worker, self._resolve_intent,
            session, message, selected, catalog)

    def _resolve_intent(self, session, message, selected, catalog):
        now = self.clock()
        self.drafts = {k: v for k, v in self.drafts.items() if now - v[0] < 300}
        previous = self.drafts.get(session, (0, {}))[1]
        intent = parse_order(message, selected, catalog, previous)
        if intent.get("quantity") == "all" and intent.get("symbol"):
            intent["quantity"] = self.gateway.holding(intent["symbol"])
            if intent["quantity"] <= 0:
                raise OrderReviewError("There is no manual paper position in this stock to sell.")
        if intent:
            if len(self.drafts) >= 256: self.drafts.pop(next(iter(self.drafts)))
            self.drafts[session] = (now, intent)
        else:
            self.drafts.pop(session, None)
        return intent

    async def cancel_pending(self, session):
        return await asyncio.get_running_loop().run_in_executor(self.worker, self._cancel_pending, session)

    def _cancel_pending(self, session):
        self.drafts.pop(session, None)
        ids = [ident for ident, ticket in self.tickets.items() if ticket["session"] == session and ticket["state"] == "pending"]
        for ident in ids:
            self._act(ident, session, False)
        return ids

    async def act(self, ident, session, confirm):
        # A disconnected client does not cancel an order already being processed.
        return await asyncio.shield(asyncio.get_running_loop().run_in_executor(
            self.worker, self._act, ident, session, confirm))

    def _prepare(self, session, args):
        now = self.clock()
        self.tickets = {k: v for k, v in self.tickets.items() if now - v["created"] < 3600}
        if len(self.tickets) >= 256:
            raise OrderReviewError("Too many reviews. Wait before preparing another order.")
        quote = self.gateway.quote(args.symbol)
        price = quote["price"]
        if not math.isfinite(price) or price <= 0:
            raise OrderReviewError("The paper-engine price is invalid.")
        held = self.gateway.holding(args.symbol)
        if args.side == "SELL" and held < args.quantity:
            raise OrderReviewError("SELL quantity exceeds your manual paper holding. Short selling is unavailable.")
        execution, fees = self.gateway.estimate(args.side, args.quantity, price)
        ident = uuid.uuid4().hex
        review = {"id": ident, **args.model_dump(), "portfolio": "manual", "order_type": "market",
                  "reference_price": price, "estimated_fill_price": execution, "estimated_fees": fees,
                  "estimated_notional": round(execution * args.quantity, 2), "held_quantity": held,
                  "price_source": quote["source"], "price_as_of": quote["as_of"],
                  "expires_at": datetime.fromtimestamp(now + 120, timezone.utc).isoformat(),
                  "state": "pending"}
        self.tickets[ident] = {"session": session, "created": now, "review": review,
                               "payload": args.model_dump(), "state": "pending"}
        self.drafts.pop(session, None)
        return dict(review)

    def _act(self, ident, session, confirm):
        ticket = self.tickets.get(ident)
        if not ticket or ticket["session"] != session:
            raise OrderReviewError("Review not found. Prepare a new paper order.")
        if ticket["state"] == "completed":
            return ticket["result"]
        if ticket["state"] != "pending":
            raise OrderReviewError("This review is no longer actionable. Check the paper desk before preparing another.")
        if not confirm:
            ticket["state"] = "cancelled"
            return {"state": "cancelled"}
        if self.clock() - ticket["created"] > 120:
            ticket["state"] = "expired"
            raise OrderReviewError("Review expired. Prepare a new order with an updated price.")
        quote = self.gateway.quote(ticket["payload"]["symbol"])
        if not math.isfinite(quote["price"]) or quote["price"] <= 0:
            raise OrderReviewError("A valid execution price is unavailable.")
        if abs(quote["price"] / ticket["review"]["reference_price"] - 1) > .01:
            ticket["state"] = "expired"
            raise OrderReviewError("Price moved more than 1%. Prepare a new order review.")
        ticket["state"] = "executing"
        try:
            result = self.gateway.execute(dict(ticket["payload"]))
        except Exception:
            ticket["state"] = "uncertain"
            raise OrderReviewError("Execution outcome is uncertain. Inspect the paper desk; this review cannot execute again.") from None
        ticket["state"] = "completed"
        ticket["result"] = {"state": "completed", "order": result}
        return ticket["result"]
