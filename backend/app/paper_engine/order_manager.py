import uuid
from datetime import datetime
from typing import Optional

from app.core.logger import setup_logger
from app.data_engine.storage.memory_buffer import memory_buffer
from app.feature_engine.feature_store import feature_store
from app.paper_engine.config import get_paper_config
from app.paper_engine.cost_simulator import cost_simulator
from app.paper_engine.execution_simulator import execution_simulator
from app.paper_engine.models import Order, Trade
from app.paper_engine.portfolio import portfolio_manager
from app.paper_engine.risk_enforcer import risk_enforcer
from app.paper_engine.storage import paper_storage

logger = setup_logger(__name__)


class OrderManager:
    def __init__(self):
        self.cfg = get_paper_config()

    def _make_id(self) -> str:
        return uuid.uuid4().hex[:16]

    def _get_current_price(self, symbol: str) -> Optional[float]:
        # Try live buffer first
        candle = memory_buffer.get_current_candle(symbol, "1minute")
        if candle:
            return float(candle.close)

        # Fallback to latest feature
        df = feature_store.get_latest(symbol, "day", rows=1)
        if not df.is_empty() and "close" in df.columns:
            return float(df["close"][0])

        return None

    def _get_current_volume(self, symbol: str) -> int:
        candle = memory_buffer.get_current_candle(symbol, "1minute")
        if candle:
            return int(candle.volume)
        return 1000000  # fallback assumption

    def _save_order(self, order: Order):
        conn = paper_storage.get_conn()
        conn.execute(
            """INSERT INTO orders
               (order_id, portfolio, symbol, side, order_type, quantity,
                requested_price, executed_price, executed_qty, stop_loss,
                target_price, status, fees, created_at, executed_at, reject_reason)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                order.order_id,
                order.portfolio,
                order.symbol,
                order.side,
                order.order_type,
                order.quantity,
                order.requested_price,
                order.executed_price,
                order.executed_qty,
                order.stop_loss,
                order.target_price,
                order.status,
                order.fees,
                order.created_at,
                order.executed_at,
                order.reject_reason,
            ),
        )
        conn.commit()
        conn.close()

    def _save_trade(self, trade: Trade):
        conn = paper_storage.get_conn()
        conn.execute(
            """INSERT INTO trades
               (trade_id, portfolio, symbol, side, qty, entry_price, exit_price,
                entry_time, exit_time, gross_pnl, net_pnl, fees, reason)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (
                trade.trade_id,
                trade.portfolio,
                trade.symbol,
                trade.side,
                trade.qty,
                trade.entry_price,
                trade.exit_price,
                trade.entry_time,
                trade.exit_time,
                trade.gross_pnl,
                trade.net_pnl,
                trade.fees,
                trade.reason,
            ),
        )

        # Update daily_pnl
        today = datetime.now().strftime("%Y-%m-%d")
        existing = conn.execute(
            "SELECT * FROM daily_pnl WHERE portfolio=? AND date=?",
            (trade.portfolio, today),
        ).fetchone()

        if existing:
            conn.execute(
                """UPDATE daily_pnl
                   SET realized_pnl=realized_pnl+?, trades_count=trades_count+1
                   WHERE portfolio=? AND date=?""",
                (trade.net_pnl, trade.portfolio, today),
            )
        else:
            conn.execute(
                """INSERT INTO daily_pnl
                   (portfolio, date, realized_pnl, trades_count)
                   VALUES (?,?,?,1)""",
                (trade.portfolio, today, trade.net_pnl),
            )
        conn.commit()
        conn.close()

    def place_order(
        self,
        portfolio: str,
        symbol: str,
        side: str,
        quantity: int,
        order_type: str = "market",
        requested_price: Optional[float] = None,
        stop_loss: Optional[float] = None,
        target_price: Optional[float] = None,
        skip_market_hours: bool = False,
    ) -> dict:
        portfolio = portfolio.lower()
        symbol = symbol.upper()
        side = side.upper()

        portfolio_manager.ensure(portfolio)

        if side not in ("BUY", "SELL"):
            return {"status": "REJECTED", "reason": "Invalid side"}
        if quantity <= 0:
            return {"status": "REJECTED", "reason": "Invalid quantity"}

        current_price = self._get_current_price(symbol)
        if current_price is None or current_price <= 0:
            return {"status": "REJECTED", "reason": "No live price available"}

        # For SELL: check existing position
        if side == "SELL":
            pos = portfolio_manager.get_position(portfolio, symbol)
            if not pos or pos["qty"] < quantity:
                return {"status": "REJECTED", "reason": "Insufficient position"}

        # Determine execution price
        if order_type == "market":
            exec_price = execution_simulator.apply_slippage(side, current_price)
        elif order_type == "limit":
            if not requested_price:
                return {"status": "REJECTED", "reason": "Limit needs price"}
            exec_price = float(requested_price)
        else:
            return {
                "status": "REJECTED",
                "reason": f"Unsupported order type: {order_type}",
            }

        # Volume + partial fill
        if portfolio == "manual":
            # User-directed simulation has no volume/position allocation caps.
            # Cash, ownership, fees and slippage are still checked normally.
            executed_qty = quantity
        else:
            volume = self._get_current_volume(symbol)
            _, executed_qty = execution_simulator.simulate_market_fill(
                side, quantity, current_price, volume
            )
        if executed_qty <= 0:
            return {"status": "REJECTED", "reason": "Zero fillable quantity"}

        turnover = exec_price * executed_qty
        fees = cost_simulator.calculate(side, turnover)
        total_cost = turnover + fees if side == "BUY" else 0.0

        # Risk checks (only for BUY entries)
        if side == "BUY":
            ok, msg = risk_enforcer.check_all(
                portfolio,
                exec_price,
                executed_qty,
                total_cost,
                skip_market_hours=skip_market_hours,
            )
            if not ok:
                order = Order(
                    order_id=self._make_id(),
                    portfolio=portfolio,
                    symbol=symbol,
                    side=side,
                    order_type=order_type,
                    quantity=quantity,
                    requested_price=requested_price,
                    status="REJECTED",
                    reject_reason=msg,
                )
                self._save_order(order)
                return {"status": "REJECTED", "reason": msg, "order_id": order.order_id}

        # Execute
        order_id = self._make_id()
        now_iso = datetime.now().isoformat()

        if side == "BUY":
            portfolio_manager.adjust_cash(portfolio, -total_cost)
            portfolio_manager.upsert_position(
                portfolio,
                symbol,
                executed_qty,
                exec_price,
                stop_loss=stop_loss,
                target_price=target_price,
            )
        else:  # SELL closes/reduces
            pos = portfolio_manager.get_position(portfolio, symbol)
            entry_price = float(pos["avg_price"])
            entry_time = pos["entry_time"]

            proceeds = turnover - fees
            portfolio_manager.adjust_cash(portfolio, proceeds)

            gross = (exec_price - entry_price) * executed_qty
            net = gross - fees
            portfolio_manager.add_realized_pnl(portfolio, net)

            # Reduce or close
            portfolio_manager.upsert_position(
                portfolio, symbol, -executed_qty, exec_price
            )

            trade = Trade(
                trade_id=self._make_id(),
                portfolio=portfolio,
                symbol=symbol,
                side="LONG",
                qty=executed_qty,
                entry_price=entry_price,
                exit_price=exec_price,
                entry_time=entry_time,
                exit_time=now_iso,
                gross_pnl=round(gross, 2),
                net_pnl=round(net, 2),
                fees=round(fees, 2),
                reason="manual_exit",
            )
            self._save_trade(trade)

        order = Order(
            order_id=order_id,
            portfolio=portfolio,
            symbol=symbol,
            side=side,
            order_type=order_type,
            quantity=quantity,
            requested_price=requested_price,
            executed_price=exec_price,
            executed_qty=executed_qty,
            stop_loss=stop_loss,
            target_price=target_price,
            status="FILLED" if executed_qty == quantity else "PARTIAL",
            fees=round(fees, 2),
            executed_at=now_iso,
        )
        self._save_order(order)

        logger.info(
            f"[{portfolio}] {side} {executed_qty} {symbol} @ ₹{exec_price} | fees ₹{fees:.2f}"
        )

        return {
            "status": order.status,
            "order_id": order.order_id,
            "executed_price": exec_price,
            "executed_qty": executed_qty,
            "fees": round(fees, 2),
            "portfolio": portfolio,
            "symbol": symbol,
            "side": side,
        }

    def close_position_market(
        self,
        portfolio: str,
        symbol: str,
        reason: str = "manual_close",
    ) -> dict:
        pos = portfolio_manager.get_position(portfolio, symbol)
        if not pos:
            return {"status": "REJECTED", "reason": "No position"}

        return self.place_order(
            portfolio=portfolio,
            symbol=symbol,
            side="SELL",
            quantity=pos["qty"],
            order_type="market",
            skip_market_hours=True,
        )


order_manager = OrderManager()
