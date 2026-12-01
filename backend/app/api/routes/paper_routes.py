from pathlib import Path
from typing import Optional

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel

from app.data_engine.storage.memory_buffer import memory_buffer
from app.feature_engine.feature_store import feature_store
from app.paper_engine.order_manager import order_manager
from app.paper_engine.performance_tracker import performance_tracker
from app.paper_engine.portfolio import portfolio_manager

router = APIRouter()


class TradeRequest(BaseModel):
    symbol: str
    side: str
    quantity: int
    order_type: str = "market"
    price: Optional[float] = None
    stop_loss: Optional[float] = None
    target_price: Optional[float] = None
    skip_market_hours: bool = True


def _get_live_prices(portfolio: str) -> dict[str, float]:
    positions = portfolio_manager.get_positions(portfolio)
    prices = {}
    for pos in positions:
        sym = pos["symbol"]
        candle = memory_buffer.get_current_candle(sym, "1minute")
        if candle:
            prices[sym] = float(candle.close)
        else:
            df = feature_store.get_latest(sym, "day", rows=1)
            if not df.is_empty() and "close" in df.columns:
                prices[sym] = float(df["close"][0])
    return prices


@router.get("/portfolio/{portfolio}")
async def get_portfolio(portfolio: str):
    portfolio = portfolio.lower()
    if portfolio not in ("manual", "agent"):
        raise HTTPException(400, "Invalid portfolio")
    prices = _get_live_prices(portfolio)
    return portfolio_manager.snapshot(portfolio, prices)


@router.post("/trade/{portfolio}")
async def place_trade(portfolio: str, req: TradeRequest):
    portfolio = portfolio.lower()
    if portfolio not in ("manual", "agent"):
        raise HTTPException(400, "Invalid portfolio")

    result = order_manager.place_order(
        portfolio=portfolio,
        symbol=req.symbol,
        side=req.side,
        quantity=req.quantity,
        order_type=req.order_type,
        requested_price=req.price,
        stop_loss=req.stop_loss,
        target_price=req.target_price,
        skip_market_hours=req.skip_market_hours,
    )
    if result["status"] == "REJECTED":
        raise HTTPException(400, result.get("reason", "Order rejected"))
    return result


@router.post("/close/{portfolio}/{symbol}")
async def close_position(portfolio: str, symbol: str):
    result = order_manager.close_position_market(portfolio.lower(), symbol.upper())
    if result["status"] == "REJECTED":
        raise HTTPException(400, result.get("reason", "Close rejected"))
    return result


@router.get("/history/{portfolio}")
async def get_history(portfolio: str, limit: int = Query(100, le=1000)):
    return {
        "portfolio": portfolio.lower(),
        "trades": performance_tracker.get_trades(portfolio.lower(), limit),
    }


@router.get("/orders/{portfolio}")
async def get_orders(portfolio: str, limit: int = Query(100, le=500)):
    return {
        "portfolio": portfolio.lower(),
        "orders": performance_tracker.get_orders(portfolio.lower(), limit),
    }


@router.get("/performance/{portfolio}")
async def get_performance(portfolio: str):
    return performance_tracker.summary(portfolio.lower())


@router.get("/daily-pnl/{portfolio}")
async def get_daily_pnl(portfolio: str, days: int = Query(30, le=365)):
    return {
        "portfolio": portfolio.lower(),
        "daily_pnl": performance_tracker.get_daily_pnl(portfolio.lower(), days),
    }


@router.get("/export/{portfolio}")
async def export_csv(portfolio: str):
    path = performance_tracker.export_csv(portfolio.lower())
    p = Path(path)
    if not p.exists():
        raise HTTPException(404, "Export failed")
    return FileResponse(path=str(p), media_type="text/csv", filename=p.name)
