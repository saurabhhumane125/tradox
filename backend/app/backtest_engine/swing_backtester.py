# backend/app/backtest_engine/swing_backtester.py
"""
Phase 16 — 4-Brain Event-Driven Swing Backtester
Brains: LightGBM + GRU_PyTorch + FinBERT_News + FII_Flow
Costs: Full Indian (STT, GST, stamp, exchange, brokerage, slippage)
Sizing: Kelly quarter-fraction sizing
SL/Target: ATR×3 / ATR×6
Validation: Event-driven execution + Walk-Forward cross validation
"""

import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Optional

import numpy as np
import polars as pl

from app.core.config import load_yaml_config
from app.core.logger import setup_logger
from app.feature_engine.feature_store import feature_store
from app.model_engine.inference.model_loader import model_loader

logger = setup_logger(__name__)

DROP_ALWAYS = {
    "date",
    "target_direction",
    "warmup_ready",
    "target_return",
    "sector",
    "target_horizon_bars",
    "datetime",
    "symbol",
    "timeframe",
    "ts",
    "future_close",
    "market_cap",
}


# ── Cost Calculator ──────────────────────────────────────────────
class IndianCostCalculator:
    def __init__(self):
        cfg = load_yaml_config("backtest_config.yaml")
        c = cfg.get("costs", {})
        e = cfg.get("execution", {})
        self.brokerage = float(e.get("brokerage_per_order", 20.0))
        self.slippage_pct = float(e.get("slippage_pct", 0.0005))
        self.stt_sell = float(c.get("stt_pct_sell", 0.00025))
        self.exchange_txn = float(c.get("exchange_txn_pct", 0.0000345))
        self.sebi = float(c.get("sebi_pct", 0.000001))
        self.gst_pct = float(c.get("gst_pct", 0.18))
        self.stamp_buy = float(c.get("stamp_duty_pct_buy", 0.00003))

    def buy_cost(self, price: float, qty: int) -> float:
        turnover = price * qty
        slip = turnover * self.slippage_pct
        brk = self.brokerage
        gst = brk * self.gst_pct
        stamp = turnover * self.stamp_buy
        exch = turnover * self.exchange_txn
        sebi = turnover * self.sebi
        return slip + brk + gst + stamp + exch + sebi

    def sell_cost(self, price: float, qty: int) -> float:
        turnover = price * qty
        slip = turnover * self.slippage_pct
        brk = self.brokerage
        gst = brk * self.gst_pct
        stt = turnover * self.stt_sell
        exch = turnover * self.exchange_txn
        sebi = turnover * self.sebi
        return slip + brk + gst + stt + exch + sebi

    def round_trip(self, entry: float, exit_: float, qty: int) -> float:
        return self.buy_cost(entry, qty) + self.sell_cost(exit_, qty)


# ── Position ─────────────────────────────────────────────────────
@dataclass
class SwingPosition:
    symbol: str
    entry_date: str
    entry_price: float
    qty: int
    sl: float
    target: float
    buy_cost: float = 0.0
    sector: str = ""
    hold_days: int = 0
    max_hold_days: int = 15


# ── 4-Brain Signal Generator ────────────────────────────────────
class FourBrainSignal:
    def __init__(self, quick_mode: bool = False):
        self.quick_mode = quick_mode
        self.clf: Any = None
        self.reg: Any = None
        self.features: list[str] = []
        self._gru_runner: Any = None
        self._feature_names: Optional[list[str]] = None
        self._init_models()

    def _init_models(self):
        self.clf = model_loader.load_classifier("day")
        self.reg = model_loader.load_regressor("day")
        raw_feats = model_loader.load_features("day") or []
        self.features = [f for f in raw_feats if f not in DROP_ALWAYS]

        if not self.quick_mode:
            try:
                from app.model_engine.inference.gru_runner import gru_runner

                self._gru_runner = gru_runner
                npz = Path("D:/tradox/models/datasets/sequences/day_sequence.npz")
                if npz.exists():
                    data = np.load(npz, allow_pickle=True)
                    if "feature_names" in data:
                        self._feature_names = [str(c) for c in data["feature_names"]]
            except Exception as e:
                logger.debug(f"GRU load skipped: {e}")

    def _get_feature_row(self, row: dict) -> np.ndarray:
        feature_row = []
        for col in self.features:
            val = row.get(col, 0.0)
            try:
                fval = float(val)
                if np.isnan(fval) or np.isinf(fval):
                    fval = 0.0
            except Exception:
                fval = 0.0
            feature_row.append(fval)
        return np.ascontiguousarray(np.array([feature_row], dtype=np.float64))

    def predict_bar(self, df_hist: pl.DataFrame, bar_idx: int, symbol: str) -> dict:
        row = df_hist.row(bar_idx, named=True)
        scores = {"up": 0.0, "down": 0.0, "sideways": 0.0}
        models_active = []
        weights_sum = 0.0

        # ── Brain 1: LightGBM (0: down, 1: sideways, 2: up) ──
        if self.clf and self.features:
            try:
                X = self._get_feature_row(row)
                dir_proba = self.clf.predict_proba(X)[0]
                scores["down"] += float(dir_proba[0]) * 0.40
                scores["sideways"] += float(dir_proba[1]) * 0.40
                scores["up"] += float(dir_proba[2]) * 0.40
                models_active.append("LightGBM")
                weights_sum += 0.40
            except Exception as e:
                logger.debug(f"LGBM inference error: {e}")

        # ── Brain 2: GRU (Sequence Model) ──
        if (
            not self.quick_mode
            and self._gru_runner
            and self._feature_names
            and bar_idx >= 60
            and bar_idx % 3 == 0
        ):
            try:
                seq_df = df_hist.slice(bar_idx - 59, 60)
                existing = set(seq_df.columns)
                missing = [c for c in self._feature_names if c not in existing]
                if missing:
                    seq_df = seq_df.with_columns(
                        [pl.lit(0.0).alias(m) for m in missing]
                    )
                seq_data = (
                    seq_df.select(self._feature_names)
                    .to_pandas()
                    .fillna(0.0)
                    .values.astype(np.float32)
                )
                seq_data = np.nan_to_num(seq_data, nan=0.0)
                tensor = np.expand_dims(seq_data, axis=0)
                gru_out = self._gru_runner.predict("day", tensor)
                if gru_out:
                    scores["down"] += float(gru_out.get("down", 0.33)) * 0.30
                    scores["sideways"] += float(gru_out.get("sideways", 0.34)) * 0.30
                    scores["up"] += float(gru_out.get("up", 0.33)) * 0.30
                    models_active.append("GRU")
                    weights_sum += 0.30
            except Exception:
                pass

        # ── Brain 3: News Sentiment ──
        news_score = float(row.get("news_sentiment_score", 0.0) or 0.0)
        if abs(news_score) > 0.01:
            if news_score > 0:
                scores["up"] += min(news_score, 1.0) * 0.15
            else:
                scores["down"] += min(abs(news_score), 1.0) * 0.15
            models_active.append("FinBERT")
            weights_sum += 0.15

        # ── Brain 4: Institutional FII Flow ──
        fii_net = float(row.get("fii_cash_net_r1", 0.0) or 0.0)
        if abs(fii_net) > 50:
            if fii_net > 0:
                scores["up"] += 0.15
            else:
                scores["down"] += 0.15
            models_active.append("FII_Flow")
            weights_sum += 0.15

        # Calibrate active brains
        if weights_sum > 0:
            for k in scores:
                scores[k] = scores[k] / weights_sum

        direction = max(scores.keys(), key=lambda k: scores[k])
        confidence = float(scores[direction])
        expected_ret = float((scores["up"] - scores["down"]) * 0.02)

        return {
            "direction": direction.upper(),
            "confidence": round(confidence, 3),
            "expected_return_pct": round(expected_ret, 5),
            "models_active": models_active,
        }


# ── Metrics ──────────────────────────────────────────────────────
class BacktestMetrics:
    @staticmethod
    def compute(trades: list[dict], equity_curve: list[float], initial: float) -> dict:
        if len(equity_curve) < 2:
            return {"error": "insufficient data"}
        if not trades:
            return {
                "total_trades": 0,
                "win_rate_pct": 0.0,
                "total_pnl_inr": 0.0,
                "total_return_pct": 0.0,
                "cagr_pct": 0.0,
                "sharpe_ratio": 0.0,
                "sortino_ratio": 0.0,
                "max_drawdown_pct": 0.0,
                "calmar_ratio": 0.0,
                "profit_factor": 0.0,
                "ending_capital": initial,
            }

        pnls = [t["pnl_net"] for t in trades]
        wins = [p for p in pnls if p > 0]
        losses = [p for p in pnls if p <= 0]
        equity = np.array(equity_curve, dtype=np.float64)
        returns = np.diff(equity) / equity[:-1]

        total_return = (equity[-1] - initial) / initial
        n_days = len(equity)
        n_years = max(n_days / 252, 0.01)
        cagr = (1 + total_return) ** (1 / n_years) - 1

        rf_daily = 0.065 / 252
        excess = returns - rf_daily
        sharpe = (
            float(np.mean(excess) / np.std(excess) * np.sqrt(252))
            if np.std(excess) > 0
            else 0.0
        )

        downside = excess[excess < 0]
        sortino = (
            float(np.mean(excess) / np.std(downside) * np.sqrt(252))
            if len(downside) > 0 and np.std(downside) > 0
            else 0.0
        )

        peak = np.maximum.accumulate(equity)
        dd = (equity - peak) / peak
        max_dd = float(np.min(dd))
        calmar = cagr / abs(max_dd) if max_dd != 0 else 0.0

        win_rate = len(wins) / len(pnls) * 100 if pnls else 0
        avg_win = float(np.mean(wins)) if wins else 0
        avg_loss = float(np.mean(losses)) if losses else 0
        profit_factor = (
            sum(wins) / abs(sum(losses)) if losses and sum(losses) != 0 else 0.0
        )

        return {
            "total_trades": len(pnls),
            "win_rate_pct": round(win_rate, 2),
            "total_pnl_inr": round(sum(pnls), 2),
            "total_return_pct": round(total_return * 100, 2),
            "cagr_pct": round(cagr * 100, 2),
            "sharpe_ratio": round(sharpe, 2),
            "sortino_ratio": round(sortino, 2),
            "max_drawdown_pct": round(max_dd * 100, 2),
            "calmar_ratio": round(calmar, 2),
            "profit_factor": round(profit_factor, 2),
            "avg_win_inr": round(avg_win, 2),
            "avg_loss_inr": round(avg_loss, 2),
            "ending_capital": round(float(equity[-1]), 2),
        }


# ── Main Backtester ──────────────────────────────────────────────
class SwingBacktester:
    def __init__(self, initial_capital: Optional[float] = None):
        cfg = load_yaml_config("backtest_config.yaml")
        self.initial_capital = initial_capital or cfg["capital"]["initial_cash"]
        self.cost_calc = IndianCostCalculator()
        self.signal_gen = FourBrainSignal()
        self.cfg = cfg
        self.risk = cfg.get("risk", {})
        self.strategy = cfg.get("strategy", {})
        self.max_positions = int(self.risk.get("max_open_positions", 5))
        self.risk_pct = float(self.risk.get("risk_per_trade_pct", 0.02))
        self.sl_atr = 3.0
        self.tgt_atr = 6.0
        self.max_hold = 15

    def run_backtest(
        self,
        symbol: str = "RELIANCE",
        days: int = 1000,
        quick_mode: bool = False,
    ) -> dict:
        self.signal_gen.quick_mode = quick_mode
        df = feature_store.load_historical(symbol, "day")
        if df.is_empty() or df.height < 120:
            return {"error": f"Insufficient data for {symbol} ({df.height} rows)"}

        df = df.tail(days)
        cash = float(self.initial_capital)
        positions: list[SwingPosition] = []
        trades: list[dict] = []
        equity_curve = [cash]

        for i in range(60, df.height - 1):
            row = df.row(i, named=True)
            next_row = df.row(i + 1, named=True)
            cur_close = float(row.get("close", 0))
            next_open = float(next_row.get("open", cur_close))
            next_high = float(next_row.get("high", next_open))
            next_low = float(next_row.get("low", next_open))
            next_close = float(next_row.get("close", next_open))
            atr = float(row.get("atr", cur_close * 0.02))
            cur_date = str(row.get("date", row.get("ts", "")))[:10]

            # ── Check exits on next bar ──
            closed = []
            for pos in positions:
                pos.hold_days += 1
                exit_price = None
                exit_type = ""

                if next_low <= pos.sl:
                    exit_price = pos.sl
                    exit_type = "SL"
                elif next_high >= pos.target:
                    exit_price = pos.target
                    exit_type = "TARGET"
                elif pos.hold_days >= pos.max_hold_days:
                    exit_price = next_close
                    exit_type = "EXPIRY"

                if exit_price:
                    sell_costs = self.cost_calc.sell_cost(exit_price, pos.qty)
                    gross_pnl = (exit_price - pos.entry_price) * pos.qty
                    net_pnl = gross_pnl - sell_costs - pos.buy_cost
                    cash += (pos.qty * exit_price) - sell_costs
                    trades.append(
                        {
                            "symbol": pos.symbol,
                            "entry_date": pos.entry_date,
                            "exit_date": cur_date,
                            "entry": pos.entry_price,
                            "exit": exit_price,
                            "qty": pos.qty,
                            "pnl_net": round(net_pnl, 2),
                            "result": "WIN" if net_pnl > 0 else "LOSS",
                            "type": exit_type,
                            "hold_days": pos.hold_days,
                        }
                    )
                    closed.append(pos)

            for p in closed:
                positions.remove(p)

            # ── Check Entry (No look-ahead, executed on next_open) ──
            if len(positions) < self.max_positions and i < df.height - 2:
                signal = self.signal_gen.predict_bar(df, i, symbol)
                direction = signal["direction"]
                confidence = signal["confidence"]
                threshold = float(self.strategy.get("signal_threshold_up", 0.45))

                if direction == "UP" and confidence >= threshold:
                    sl = next_open - (atr * self.sl_atr)
                    target = next_open + (atr * self.tgt_atr)
                    risk_per_share = next_open - sl

                    if risk_per_share > 0:
                        win_prob = confidence
                        win_loss_ratio = (target - next_open) / risk_per_share
                        kelly_full = (
                            (
                                (win_prob * win_loss_ratio - (1 - win_prob))
                                / win_loss_ratio
                            )
                            if win_loss_ratio > 0
                            else 0
                        )
                        kelly_frac = max(kelly_full * 0.25, 0.01)
                        risk_capital = cash * min(kelly_frac, self.risk_pct)
                        qty = int(risk_capital / risk_per_share)

                        if qty > 0:
                            buy_costs = self.cost_calc.buy_cost(next_open, qty)
                            total_cost = (qty * next_open) + buy_costs
                            if cash >= total_cost:
                                cash -= total_cost
                                positions.append(
                                    SwingPosition(
                                        symbol=symbol,
                                        entry_date=cur_date,
                                        entry_price=next_open,
                                        qty=qty,
                                        sl=round(sl, 2),
                                        target=round(target, 2),
                                        buy_cost=buy_costs,
                                        hold_days=0,
                                        max_hold_days=self.max_hold,
                                    )
                                )

            mtm = sum(p.qty * cur_close for p in positions)
            equity_curve.append(cash + mtm)

        # Force close remaining at end
        for pos in positions:
            last_close = float(df.row(df.height - 1, named=True).get("close", 0))
            sell_costs = self.cost_calc.sell_cost(last_close, pos.qty)
            gross = (last_close - pos.entry_price) * pos.qty
            net = gross - sell_costs - pos.buy_cost
            cash += (pos.qty * last_close) - sell_costs
            trades.append(
                {
                    "symbol": pos.symbol,
                    "entry_date": pos.entry_date,
                    "exit_date": "EOD",
                    "entry": pos.entry_price,
                    "exit": last_close,
                    "qty": pos.qty,
                    "pnl_net": round(net, 2),
                    "result": "WIN" if net > 0 else "LOSS",
                    "type": "FORCE_CLOSE",
                    "hold_days": pos.hold_days,
                }
            )

        metrics = BacktestMetrics.compute(trades, equity_curve, self.initial_capital)
        metrics["symbol"] = symbol
        metrics["trades"] = trades[-20:]
        return metrics

    def run_walk_forward(
        self,
        symbol: str = "RELIANCE",
        train_years: int = 3,
        test_months: int = 6,
        quick_mode: bool = True,
    ) -> dict:
        df = feature_store.load_historical(symbol, "day")
        if df.is_empty() or df.height < 500:
            return {"error": "Need 500+ rows for walk-forward"}

        total_days = df.height
        train_days = train_years * 252
        test_days = test_months * 21
        fold_results = []

        start = train_days
        fold = 1
        while start + test_days <= total_days:
            test_df = df.slice(start, test_days)
            test_symbol = f"{symbol}_wf{fold}"
            feature_store.save_historical(test_symbol, "day", test_df)

            result = self.run_backtest(
                test_symbol, days=test_days, quick_mode=quick_mode
            )
            if "error" not in result:
                fold_results.append(
                    {
                        "fold": fold,
                        "return_pct": result.get("total_return_pct", 0.0),
                        "sharpe": result.get("sharpe_ratio", 0.0),
                        "max_dd": result.get("max_drawdown_pct", 0.0),
                        "trades": result.get("total_trades", 0),
                    }
                )

            start += test_days
            fold += 1

        if not fold_results:
            return {"error": "No valid folds"}

        avg_return = np.mean([f["return_pct"] for f in fold_results])
        avg_sharpe = np.mean([f["sharpe"] for f in fold_results])
        worst_dd = min([f["max_dd"] for f in fold_results])

        return {
            "symbol": symbol,
            "folds": len(fold_results),
            "avg_return_pct": round(float(avg_return), 2),
            "avg_sharpe": round(float(avg_sharpe), 2),
            "worst_max_dd_pct": round(float(worst_dd), 2),
            "fold_details": fold_results,
            "consistent": bool(avg_sharpe > 0.5 and worst_dd > -20),
        }

    def generate_report(self, result: dict) -> str:
        out_dir = Path(
            self.cfg.get("reporting", {}).get("output_dir", "D:/tradox/backtests")
        )
        out_dir.mkdir(parents=True, exist_ok=True)
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        sym = result.get("symbol", "UNKNOWN")
        path = out_dir / f"swing_{sym}_{ts}.json"

        report = {k: v for k, v in result.items() if k != "trades"}
        report["trade_sample"] = result.get("trades", [])[:10]

        with open(path, "w") as f:
            json.dump(report, f, indent=2, default=str)

        logger.info(f"Report saved: {path}")
        return str(path)


swing_backtester = SwingBacktester()
