from datetime import datetime
from typing import Optional

from app.core.logger import setup_logger
from app.paper_engine.config import get_paper_config
from app.paper_engine.storage import paper_storage

logger = setup_logger(__name__)


class PortfolioManager:
    def __init__(self):
        self.cfg = get_paper_config()

    def ensure(self, portfolio: str) -> dict:
        conn = paper_storage.get_conn()
        row = conn.execute(
            "SELECT * FROM portfolios WHERE portfolio=?", (portfolio,)
        ).fetchone()

        if row is None:
            initial = self.cfg.initial_cash(portfolio)
            conn.execute(
                "INSERT INTO portfolios (portfolio, cash, realized_pnl) VALUES (?,?,?)",
                (portfolio, initial, 0.0),
            )
            conn.commit()
            row = conn.execute(
                "SELECT * FROM portfolios WHERE portfolio=?", (portfolio,)
            ).fetchone()
            logger.info(f"Portfolio created: {portfolio} @ ₹{initial}")

        result = dict(row)
        conn.close()
        return result

    def get_cash(self, portfolio: str) -> float:
        self.ensure(portfolio)
        conn = paper_storage.get_conn()
        row = conn.execute(
            "SELECT cash FROM portfolios WHERE portfolio=?", (portfolio,)
        ).fetchone()
        conn.close()
        return float(row["cash"])

    def adjust_cash(self, portfolio: str, delta: float):
        conn = paper_storage.get_conn()
        conn.execute(
            "UPDATE portfolios SET cash=cash+?, updated_at=datetime('now') WHERE portfolio=?",
            (delta, portfolio),
        )
        conn.commit()
        conn.close()

    def add_realized_pnl(self, portfolio: str, pnl: float):
        conn = paper_storage.get_conn()
        conn.execute(
            "UPDATE portfolios SET realized_pnl=realized_pnl+?, updated_at=datetime('now') WHERE portfolio=?",
            (pnl, portfolio),
        )
        conn.commit()
        conn.close()

    def get_positions(self, portfolio: str) -> list[dict]:
        conn = paper_storage.get_conn()
        rows = conn.execute(
            "SELECT * FROM positions WHERE portfolio=?", (portfolio,)
        ).fetchall()
        conn.close()
        return [dict(r) for r in rows]

    def get_position(self, portfolio: str, symbol: str) -> Optional[dict]:
        conn = paper_storage.get_conn()
        row = conn.execute(
            "SELECT * FROM positions WHERE portfolio=? AND symbol=?",
            (portfolio, symbol),
        ).fetchone()
        conn.close()
        return dict(row) if row else None

    def upsert_position(
        self,
        portfolio: str,
        symbol: str,
        qty: int,
        avg_price: float,
        stop_loss: Optional[float] = None,
        target_price: Optional[float] = None,
    ):
        conn = paper_storage.get_conn()
        existing = conn.execute(
            "SELECT * FROM positions WHERE portfolio=? AND symbol=?",
            (portfolio, symbol),
        ).fetchone()

        if existing:
            new_qty = existing["qty"] + qty
            if new_qty == 0:
                conn.execute(
                    "DELETE FROM positions WHERE portfolio=? AND symbol=?",
                    (portfolio, symbol),
                )
            else:
                # weighted avg only if adding same side
                if (existing["qty"] > 0 and qty > 0) or (
                    existing["qty"] < 0 and qty < 0
                ):
                    total_cost = (existing["avg_price"] * existing["qty"]) + (
                        avg_price * qty
                    )
                    new_avg = total_cost / new_qty
                else:
                    new_avg = existing["avg_price"]

                conn.execute(
                    """UPDATE positions
                       SET qty=?, avg_price=?, stop_loss=?, target_price=?
                       WHERE portfolio=? AND symbol=?""",
                    (new_qty, new_avg, stop_loss, target_price, portfolio, symbol),
                )
        else:
            conn.execute(
                """INSERT INTO positions
                   (portfolio, symbol, qty, avg_price, stop_loss, target_price, entry_time)
                   VALUES (?,?,?,?,?,?,?)""",
                (
                    portfolio,
                    symbol,
                    qty,
                    avg_price,
                    stop_loss,
                    target_price,
                    datetime.now().isoformat(),
                ),
            )
        conn.commit()
        conn.close()

    def close_position(self, portfolio: str, symbol: str):
        conn = paper_storage.get_conn()
        conn.execute(
            "DELETE FROM positions WHERE portfolio=? AND symbol=?",
            (portfolio, symbol),
        )
        conn.commit()
        conn.close()

    def snapshot(self, portfolio: str, live_prices: dict[str, float]) -> dict:
        self.ensure(portfolio)
        conn = paper_storage.get_conn()
        pf = conn.execute(
            "SELECT * FROM portfolios WHERE portfolio=?", (portfolio,)
        ).fetchone()
        positions = conn.execute(
            "SELECT * FROM positions WHERE portfolio=?", (portfolio,)
        ).fetchall()
        conn.close()

        cash = float(pf["cash"])
        realized = float(pf["realized_pnl"])
        unrealized = 0.0
        pos_list = []

        for p in positions:
            sym = p["symbol"]
            cur = float(live_prices.get(sym, p["avg_price"]))
            upnl = (cur - p["avg_price"]) * p["qty"]
            unrealized += upnl
            pos_list.append(
                {
                    "symbol": sym,
                    "qty": p["qty"],
                    "avg_price": p["avg_price"],
                    "current_price": cur,
                    "unrealized_pnl": round(upnl, 2),
                    "unrealized_pnl_pct": round(
                        ((cur - p["avg_price"]) / p["avg_price"]) * 100
                        if p["avg_price"] > 0
                        else 0,
                        2,
                    ),
                    "stop_loss": p["stop_loss"],
                    "target_price": p["target_price"],
                    "entry_time": p["entry_time"],
                    "market_value": round(cur * p["qty"], 2),
                }
            )

        positions_value = sum(pos["market_value"] for pos in pos_list)
        equity = cash + positions_value

        return {
            "portfolio": portfolio,
            "cash": round(cash, 2),
            "equity": round(equity, 2),
            "positions_value": round(positions_value, 2),
            "unrealized_pnl": round(unrealized, 2),
            "realized_pnl": round(realized, 2),
            "positions": pos_list,
            "open_positions_count": len(pos_list),
        }


portfolio_manager = PortfolioManager()
