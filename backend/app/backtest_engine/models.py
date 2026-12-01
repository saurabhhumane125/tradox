from dataclasses import dataclass, field
from typing import Optional


@dataclass
class Order:
    symbol: str
    side: str
    qty: int
    requested_price: float
    executed_price: float
    timestamp: str
    fees: float = 0.0
    order_type: str = "market"


@dataclass
class Position:
    symbol: str
    qty: int
    entry_price: float
    entry_time: str
    stop_loss: Optional[float] = None
    target_price: Optional[float] = None
    current_price: Optional[float] = None

    def market_value(self) -> float:
        px = self.current_price if self.current_price is not None else self.entry_price
        return self.qty * px

    def unrealized_pnl(self) -> float:
        px = self.current_price if self.current_price is not None else self.entry_price
        return (px - self.entry_price) * self.qty


@dataclass
class Trade:
    symbol: str
    qty: int
    entry_price: float
    exit_price: float
    entry_time: str
    exit_time: str
    gross_pnl: float
    net_pnl: float
    fees: float
    reason: str


@dataclass
class Portfolio:
    cash: float
    positions: dict[str, Position] = field(default_factory=dict)
    trades: list[Trade] = field(default_factory=list)

    def equity(self) -> float:
        return self.cash + sum(p.market_value() for p in self.positions.values())

    def open_positions_count(self) -> int:
        return len(self.positions)
