from typing import Optional

from pydantic import BaseModel


class StockInfo(BaseModel):
    symbol: str
    name: str
    sector: str
    market_cap: str


class OHLCVCandle(BaseModel):
    date: Optional[str] = None
    datetime: Optional[str] = None
    open: float
    high: float
    low: float
    close: float
    volume: int


class UniverseResponse(BaseModel):
    total: int
    stocks: list[StockInfo]


class CandleResponse(BaseModel):
    symbol: str
    interval: str
    candles: list[dict]
