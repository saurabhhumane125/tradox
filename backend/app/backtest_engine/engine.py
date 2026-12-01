import polars as pl

from app.backtest_engine.config import get_backtest_config
from app.backtest_engine.metrics import BacktestMetrics
from app.backtest_engine.portfolio_manager import PortfolioManager
from app.core.logger import setup_logger
from app.feature_engine.feature_store import feature_store
from app.feature_engine.services.live_feature_service import LiveFeatureService
from app.model_engine.inference.predictor import predictor

logger = setup_logger(__name__)


class BacktestEngine:
    def __init__(self):
        self.cfg = get_backtest_config()
        self.pm = PortfolioManager()
        self.metrics = BacktestMetrics()
        self.feature_service = LiveFeatureService()
        self.strategy_cfg = self.cfg.strategy()

    async def run_symbol(
        self, symbol: str, timeframe: str, raw_df: pl.DataFrame
    ) -> dict:
        if raw_df.is_empty():
            return {
                "symbol": symbol,
                "timeframe": timeframe,
                "error": "raw dataframe empty",
            }

        sort_col = "date" if timeframe == "day" else "datetime"
        data = raw_df.sort(sort_col)

        portfolio = self.pm.create()

        warmup = max(250, 50)
        if data.height <= warmup:
            return {
                "symbol": symbol,
                "timeframe": timeframe,
                "error": "not enough rows for warmup",
            }

        for i in range(warmup, data.height):
            hist = data.slice(0, i + 1)

            # rebuild latest features up to current candle only
            result = await self.feature_service.build_historical_from_df(
                symbol=symbol, timeframe=timeframe, raw_df=hist
            )

            latest_df = feature_store.get_latest(symbol, timeframe, rows=1)
            if latest_df.is_empty():
                continue

            close_price = float(latest_df["close"][0])
            ts_val = str(latest_df["ts"][0])

            # update mark-to-market
            self.pm.update_mark(portfolio, symbol, close_price)

            # manage open position
            pos = portfolio.positions.get(symbol)
            if pos:
                stop_loss = pos.stop_loss
                target_price = pos.target_price

                if stop_loss is not None and close_price <= stop_loss:
                    self.pm.close_position(
                        portfolio, symbol, close_price, ts_val, "stop_loss"
                    )
                    continue

                if target_price is not None and close_price >= target_price:
                    self.pm.close_position(
                        portfolio, symbol, close_price, ts_val, "target"
                    )
                    continue

            # no duplicate position
            if symbol in portfolio.positions:
                continue

            pred = predictor.predict(symbol, timeframe)
            if "error" in pred:
                continue

            up_prob = pred["direction_probabilities"]["up"]
            pred_ret_pct = pred["predicted_return_pct"] / 100.0

            if up_prob < float(self.strategy_cfg["signal_threshold_up"]):
                continue

            if pred_ret_pct < self.cfg.min_expected_move_pct():
                continue

            atr = None
            if "atr" in latest_df.columns:
                atr = float(latest_df["atr"][0])

            if atr is None or atr <= 0:
                continue

            stop_loss = close_price - (
                atr * float(self.strategy_cfg["stop_loss_atr_mult"])
            )
            target_price = close_price + (
                atr * float(self.strategy_cfg["target_atr_mult"])
            )

            self.pm.open_long(
                portfolio=portfolio,
                symbol=symbol,
                price=close_price,
                ts=ts_val,
                stop_loss=stop_loss,
                target_price=target_price,
            )

        # close remaining position at last candle
        if symbol in portfolio.positions:
            last_df = feature_store.get_latest(symbol, timeframe, rows=1)
            if not last_df.is_empty():
                final_price = float(last_df["close"][0])
                final_ts = str(last_df["ts"][0])
                self.pm.close_position(
                    portfolio, symbol, final_price, final_ts, "end_of_backtest"
                )

        return {
            "symbol": symbol,
            "timeframe": timeframe,
            "summary": self.metrics.summary(portfolio),
            "trades": [t.__dict__ for t in portfolio.trades],
            "final_cash": round(portfolio.cash, 2),
            "final_equity": round(portfolio.equity(), 2),
        }
