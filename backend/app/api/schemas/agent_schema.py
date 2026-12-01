from typing import Optional

from pydantic import BaseModel


class AgentStatus(BaseModel):
    enabled: bool
    mode: str
    active_positions: int
    daily_pnl: float
    trades_today: int
    last_action: Optional[str]


class AgentConfig(BaseModel):
    mode: str = "paper"
    max_positions: int = 5
    risk_per_trade_pct: float = 0.02
    max_daily_loss_pct: float = 0.02
