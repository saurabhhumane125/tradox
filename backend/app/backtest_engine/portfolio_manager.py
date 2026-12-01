from app.backtest_engine.config import get_backtest_config
from app.backtest_engine.cost_model import CostModel
from app.backtest_engine.execution import ExecutionModel
from app.backtest_engine.models import Portfolio, Position, Trade


class PortfolioManager:
    def __init__(self):
        self.cfg = get_backtest_config()
        self.costs = CostModel()
        self.exec_model = ExecutionModel()

    def create(self) -> Portfolio:
        return Portfolio(cash=self.cfg.initial_cash())

    def can_open(self, portfolio: Portfolio, price: float) -> bool:
        if portfolio.open_positions_count() >= self.cfg.max_open_positions():
            return False
        max_alloc = portfolio.equity() * self.cfg.max_position_pct()
        return max_alloc >= price

    def position_size(self, portfolio: Portfolio, price: float) -> int:
        alloc = portfolio.equity() * self.cfg.max_position_pct()
        qty = int(alloc // price)
        return max(0, qty)

    def open_long(
        self,
        portfolio: Portfolio,
        symbol: str,
        price: float,
        ts: str,
        stop_loss: float | None = None,
        target_price: float | None = None,
    ) -> bool:
        if symbol in portfolio.positions:
            return False
        if not self.can_open(portfolio, price):
            return False

        qty = self.position_size(portfolio, price)
        if qty <= 0:
            return False

        exec_price = self.exec_model.apply_slippage("buy", price)
        turnover = exec_price * qty
        fees = self.costs.calculate("buy", turnover)
        total_cost = turnover + fees

        if total_cost > portfolio.cash:
            return False

        portfolio.cash -= total_cost
        portfolio.positions[symbol] = Position(
            symbol=symbol,
            qty=qty,
            entry_price=exec_price,
            entry_time=ts,
            stop_loss=stop_loss,
            target_price=target_price,
            current_price=exec_price,
        )
        return True

    def update_mark(self, portfolio: Portfolio, symbol: str, price: float):
        if symbol in portfolio.positions:
            portfolio.positions[symbol].current_price = price

    def close_position(
        self,
        portfolio: Portfolio,
        symbol: str,
        price: float,
        ts: str,
        reason: str,
    ) -> bool:
        pos = portfolio.positions.get(symbol)
        if not pos:
            return False

        exec_price = self.exec_model.apply_slippage("sell", price)
        turnover = exec_price * pos.qty
        fees = self.costs.calculate("sell", turnover)
        gross = (exec_price - pos.entry_price) * pos.qty
        net = gross - fees

        portfolio.cash += turnover - fees
        portfolio.trades.append(
            Trade(
                symbol=symbol,
                qty=pos.qty,
                entry_price=pos.entry_price,
                exit_price=exec_price,
                entry_time=pos.entry_time,
                exit_time=ts,
                gross_pnl=gross,
                net_pnl=net,
                fees=fees,
                reason=reason,
            )
        )
        del portfolio.positions[symbol]
        return True
