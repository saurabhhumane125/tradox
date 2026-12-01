from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional


@dataclass
class Order:
    order_id: str
    portfolio: str
    symbol: str
    side: str
    order_type: str
    quantity: int
    requested_price: Optional[float] = None
    executed_price: Optional[float] = None
    executed_qty: int = 0
    stop_loss: Optional[float] = None
    target_price: Optional[float] = None
    status: str = "PENDING"
    fees: float = 0.0
    created_at: str = field(default_factory=lambda: datetime.now().isoformat())
    executed_at: Optional[str] = None
    reject_reason: Optional[str] = None


@dataclass
class Position:
    symbol: str
    portfolio: str
    qty: int
    avg_price: float
    current_price: float
    stop_loss: Optional[float] = None
    target_price: Optional[float] = None
    entry_time: str = field(default_factory=lambda: datetime.now().isoformat())

    def market_value(self) -> float:
        return self.qty * self.current_price

    def unrealized_pnl(self) -> float:
        return (self.current_price - self.avg_price) * self.qty

    def unrealized_pnl_pct(self) -> float:
        if self.avg_price <= 0:
            return 0.0
        return ((self.current_price - self.avg_price) / self.avg_price) * 100


@dataclass
class Trade:
    trade_id: str
    portfolio: str
    symbol: str
    side: str
    qty: int
    entry_price: float
    exit_price: float
    entry_time: str
    exit_time: str
    gross_pnl: float
    net_pnl: float
    fees: float
    reason: str
