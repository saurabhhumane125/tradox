from app.backtest_engine.engine import BacktestEngine
from app.backtest_engine.report import BacktestReport
from app.core.logger import setup_logger
from app.data_engine.storage.sqlite_handler import SQLiteHandler

logger = setup_logger(__name__)


class BacktestRunner:
    def __init__(self):
        self.engine = BacktestEngine()
        self.report = BacktestReport()
        self.db = SQLiteHandler()

    async def run(self, symbol: str, timeframe: str, lookback_rows: int = 400) -> dict:
        if timeframe == "day":
            raw = await self.db.get_daily_candles(symbol, lookback_rows)
        else:
            raw = await self.db.get_intraday_candles(symbol, timeframe, lookback_rows)
        if raw.is_empty():
            return {"error": "no data"}

        result = await self.engine.run_symbol(symbol, timeframe, raw)
        report_path = self.report.save_json(
            {"symbol": symbol, "timeframe": timeframe, "lookback_rows": lookback_rows},
            result,
        )
        result["report_path"] = report_path
        return result
