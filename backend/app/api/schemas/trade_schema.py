from typing import Optional

from pydantic import BaseModel


class TradeRequest(BaseModel):
    symbol: str
    side: str
    quantity: int
    price: Optional[float] = None
    stop_loss: Optional[float] = None
    target_price: Optional[float] = None
    order_type: str = "market"


class TradeResponse(BaseModel):
    trade_id: str
    symbol: str
    side: str
    quantity: int
    executed_price: float
    fees: float
    status: str
    timestamp: str


class PortfolioResponse(BaseModel):
    cash: float
    equity: float
    positions: list[dict]
    unrealized_pnl: float
    realized_pnl: float
