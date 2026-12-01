import asyncio

from app.core.logger import setup_logger
from app.data_engine.storage.memory_buffer import memory_buffer
from app.feature_engine.feature_store import feature_store
from app.paper_engine.order_manager import order_manager
from app.paper_engine.portfolio import portfolio_manager

logger = setup_logger(__name__)


class PositionTracker:
    """Monitors open positions, auto-executes SL/target hits."""

    def __init__(self):
        self._running = False

    def _get_current_price(self, symbol: str) -> float | None:
        candle = memory_buffer.get_current_candle(symbol, "1minute")
        if candle:
            return float(candle.close)
        df = feature_store.get_latest(symbol, "day", rows=1)
        if not df.is_empty() and "close" in df.columns:
            return float(df["close"][0])
        return None

    def _check_position(self, portfolio: str, pos: dict) -> str | None:
        sym = pos["symbol"]
        cur = self._get_current_price(sym)
        if cur is None:
            return None

        sl = pos.get("stop_loss")
        tgt = pos.get("target_price")

        if sl and cur <= float(sl):
            return "stop_loss_hit"
        if tgt and cur >= float(tgt):
            return "target_hit"
        return None

    async def check_all_positions(self):
        for portfolio in ["manual", "agent"]:
            positions = portfolio_manager.get_positions(portfolio)
            for pos in positions:
                trigger = self._check_position(portfolio, pos)
                if trigger:
                    logger.info(
                        f"[{portfolio}] {trigger} for {pos['symbol']}, auto-closing"
                    )
                    order_manager.close_position_market(
                        portfolio, pos["symbol"], reason=trigger
                    )

    async def start_loop(self, interval_seconds: int = 30):
        self._running = True
        logger.info("Position tracker started")
        while self._running:
            try:
                await self.check_all_positions()
            except Exception as e:
                logger.error(f"Position tracker error: {e}")
            await asyncio.sleep(interval_seconds)

    def stop(self):
        self._running = False


position_tracker = PositionTracker()
