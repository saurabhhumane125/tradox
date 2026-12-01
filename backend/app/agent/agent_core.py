# backend/app/agent/agent_core.py

import asyncio

from app.agent.config import get_agent_config
from app.agent.decision_logger import decision_logger
from app.agent.event_guard import event_guard
from app.agent.kill_switch import kill_switch
from app.agent.multi_tf_confluence import multi_tf_confluence
from app.agent.portfolio.leverage_engine import (
    compounding_engine,
    heat_manager,
    leverage_engine,
)
from app.agent.position_sizer import position_sizer
from app.agent.regime_detector import regime_detector
from app.agent.safety_rails import safety_rails
from app.agent.scorer import opportunity_scorer
from app.agent.sector_guard import sector_guard
from app.agent.storage import agent_storage
from app.agent.strategy.dynamic_brain_selector import dynamic_brain_selector
from app.agent.strategy.strategy_selector import strategy_selector
from app.agent.trailing_sl import trailing_sl_manager
from app.core.config import get_stocks_config
from app.core.logger import setup_logger
from app.feature_engine.feature_store import feature_store
from app.news_engine.news_db import news_db
from app.notifications.telegram_bot import telegram
from app.paper_engine.order_manager import order_manager
from app.paper_engine.portfolio import portfolio_manager
from app.prediction_engine.aggregator import prediction_aggregator

logger = setup_logger(__name__)


class AgentCore:
    def __init__(self):
        self.cfg = get_agent_config()
        self._running = False
        self._task = None
        stocks_cfg = get_stocks_config()["universe"]["stocks"]
        self._sector_map = {
            s["symbol"].strip().upper(): s.get("sector", "") for s in stocks_cfg
        }

    async def _evaluate_symbol_tf(self, symbol: str, timeframe: str) -> list[dict]:
        """Return candidate decisions for a symbol on a timeframe."""
        candidates = []

        try:
            pred = await prediction_aggregator.predict(symbol, timeframe)
            if "error" in pred:
                return []

            regime = regime_detector.detect(symbol, timeframe)
            df = feature_store.get_latest(symbol, timeframe, rows=1)
            if df.is_empty():
                return []
            features = df.to_dicts()[0]

            # Phase 19: Dynamic LinUCB Strategy Arm & Brain Weights
            bandit_selection = dynamic_brain_selector.select_strategy(features)
            arm = bandit_selection["arm"]
            brain_weights = bandit_selection["brain_weights"]

            news = news_db.get_symbol_sentiment(symbol)
            news_score = float(news.get("score") or 0.0)

            strats = strategy_selector.select(regime["regime"], timeframe=timeframe)
            for strat in strats:
                result = strat.evaluate(symbol, timeframe, features, pred, regime)
                if result["signal"] not in ("BUY", "SELL"):
                    continue

                atr = float(result.get("atr") or features.get("atr") or 0.0)
                current_price = float(pred.get("current_price") or 0.0)
                if current_price <= 0 or atr <= 0:
                    continue

                score = opportunity_scorer.score(
                    result, pred, timeframe, news_score, atr, current_price
                )

                candidates.append(
                    {
                        "symbol": symbol,
                        "timeframe": timeframe,
                        "strategy": strat.name,
                        "signal": result["signal"],
                        "score": score["final_score"],
                        "components": score["components"],
                        "reason": result["reason"],
                        "prediction": pred,
                        "regime": regime,
                        "atr": atr,
                        "current_price": current_price,
                        "strategy_result": result,
                        "bandit_arm": arm,
                        "brain_weights": brain_weights,
                    }
                )

        except Exception as e:
            logger.error(f"evaluate error {symbol} {timeframe}: {e}")

        return candidates

    async def _gather_candidates(self) -> list[dict]:
        stocks = get_stocks_config()["universe"]["stocks"]
        symbols = [s["symbol"].strip().upper() for s in stocks]
        tfs = self.cfg.active_timeframes()

        all_candidates = []
        for symbol in symbols:
            for tf in tfs:
                cands = await self._evaluate_symbol_tf(symbol, tf)
                all_candidates.extend(cands)

        best_per_symbol = {}
        for c in all_candidates:
            sym = c["symbol"]
            if sym not in best_per_symbol or c["score"] > best_per_symbol[sym]["score"]:
                best_per_symbol[sym] = c

        return sorted(best_per_symbol.values(), key=lambda x: x["score"], reverse=True)

    def _build_order_params(self, cand: dict) -> dict:
        price = float(cand["current_price"])
        atr = float(cand["atr"])
        strat_result = cand.get("strategy_result", {})
        sl_mult = float(strat_result.get("sl_mult", 1.5))
        tgt_mult = float(strat_result.get("tgt_mult", 2.0))

        is_buy = cand["signal"] == "BUY"
        stop_loss = round(price - atr * sl_mult if is_buy else price + atr * sl_mult, 2)
        target = round(price + atr * tgt_mult if is_buy else price - atr * tgt_mult, 2)

        # Base sizing via Kelly Position Sizer
        atr_ratio = atr / price if price > 0 else None
        sizing = position_sizer.calculate(
            price=price,
            stop_loss=stop_loss,
            symbol=cand["symbol"],
            atr_ratio=atr_ratio,
        )

        base_qty = int(sizing.get("quantity", 0))

        # Phase 20A: Leverage + Compounding Multipliers
        trade_type = "swing" if cand["timeframe"] == "day" else "intraday"
        leverage = leverage_engine.get_leverage(trade_type)

        equity_val = self._get_agent_equity()

        comp = compounding_engine.get_effective_capital(equity_val)
        risk_mult = float(comp.get("risk_multiplier", 1.0))
        size_guard = float(cand.get("_size_mult", 1.0))

        # Final sized quantity with safety caps
        adjusted_qty = int(base_qty * leverage * risk_mult * size_guard)

        return {
            "price": price,
            "stop_loss": stop_loss,
            "target_price": target,
            "target2_price": round(
                price + atr * (tgt_mult * 1.5)
                if is_buy
                else price - atr * (tgt_mult * 1.5),
                2,
            ),
            "quantity": adjusted_qty,
            "leverage": leverage,
            "compounding_mode": comp.get("mode", "GROWTH"),
            "sizing": sizing,
            "hold_type": strat_result.get("hold_type", "intraday"),
        }

    async def _try_execute(self, cand: dict) -> dict:
        symbol = cand["symbol"]

        # Score threshold
        if cand["score"] < self.cfg.min_confidence():
            return {
                "decision": "SKIP",
                "reason": f"score {cand['score']} below threshold",
            }

        # Sector guard
        ok, msg = sector_guard.check(symbol)
        if not ok:
            return {"decision": "SKIP", "reason": msg}

        # Multi-timeframe confluence gate
        conf = multi_tf_confluence.check(symbol, cand["timeframe"], cand["signal"])
        if not conf["ok"]:
            return {"decision": "SKIP", "reason": f"mtf-confluence: {conf['reason']}"}

        # Event guard (earnings/RBI/budget/expiry)
        sector = self._sector_map.get(symbol, "")
        guard = event_guard.check(symbol, sector, cand["score"])
        if not guard["ok"]:
            return {"decision": "BLOCKED", "reason": f"event-guard: {guard['reason']}"}
        cand["_size_mult"] = guard.get("size_multiplier", 1.0)

        # Build order params
        params = self._build_order_params(cand)
        if params["quantity"] <= 0:
            return {"decision": "SKIP", "reason": "quantity = 0 after risk multipliers"}

        # Phase 20A: Portfolio Heat Cap Check
        positions = portfolio_manager.get_positions("agent")
        capital = self._get_agent_equity()

        new_risk_pct = (
            (abs(params["price"] - params["stop_loss"]) * params["quantity"] / capital)
            * 100.0
            if capital > 0
            else 0.0
        )

        if not heat_manager.can_add_position(positions, capital, new_risk_pct):
            return {
                "decision": "BLOCKED",
                "reason": f"portfolio heat cap exceeded (+{new_risk_pct:.1f}%)",
            }

        add_value = params["price"] * params["quantity"]

        # Safety preflight
        ok, msg = safety_rails.preflight(symbol, add_value, skip_market_hours=True)
        if not ok:
            return {"decision": "BLOCKED", "reason": msg}

        mode = self.cfg.mode()

        # Signal payload for Telegram dispatch
        signal_card = {
            "arm": cand.get("bandit_arm", "MOMENTUM"),
            "symbol": symbol,
            "direction": cand["signal"],
            "entry": params["price"],
            "sl": params["stop_loss"],
            "target1": params["target_price"],
            "target2": params["target2_price"],
            "confidence": float(cand["prediction"].get("confidence", cand["score"])),
            "risk_reward": round(
                abs(params["target_price"] - params["price"])
                / max(0.01, abs(params["price"] - params["stop_loss"])),
                2,
            ),
            "leverage": params["leverage"],
            "compounding_mode": params["compounding_mode"],
        }

        # SEMI-AUTO → save suggestion + dispatch Telegram
        if mode == "semi-auto":
            conn = agent_storage.get_conn()
            conn.execute(
                """INSERT INTO suggestions
                   (symbol, timeframe, side, score, confidence,
                    stop_loss, target_price, quantity, reason)
                   VALUES (?,?,?,?,?,?,?,?,?)""",
                (
                    symbol,
                    cand["timeframe"],
                    cand["signal"],
                    cand["score"],
                    cand["prediction"].get("confidence", 0),
                    params["stop_loss"],
                    params["target_price"],
                    params["quantity"],
                    f"{cand['strategy']} · {cand['reason']}",
                ),
            )
            conn.commit()
            conn.close()

            asyncio.create_task(telegram.send_trade_signal(signal_card))
            return {"decision": "SUGGESTED", "reason": "awaiting approval"}

        # PAPER or FULL-AUTO → execute on agent portfolio + dispatch Telegram
        result = order_manager.place_order(
            portfolio="agent",
            symbol=symbol,
            side=cand["signal"],
            quantity=params["quantity"],
            order_type="market",
            stop_loss=params["stop_loss"],
            target_price=params["target_price"],
            skip_market_hours=True,
        )

        if result["status"] in ("FILLED", "PARTIAL"):
            safety_rails.set_symbol_cooldown(symbol)
            asyncio.create_task(telegram.send_trade_signal(signal_card))
            return {"decision": "EXECUTED", "order": result}
        return {"decision": "REJECTED", "reason": result.get("reason", "unknown")}

    async def _manage_open_positions(self):
        positions = portfolio_manager.get_positions("agent")
        for pos in positions:
            sym = pos["symbol"]
            df = feature_store.get_latest(sym, "day", rows=1)
            if df.is_empty() or "close" not in df.columns:
                continue
            cur = float(df["close"][0])
            trailing_sl_manager.update_position("agent", sym, cur)

    async def run_once(self) -> dict:
        if kill_switch.is_active():
            return {"status": "halted", "reason": "kill switch active"}
        if not self.cfg.enabled():
            return {"status": "disabled"}

        await self._manage_open_positions()

        candidates = await self._gather_candidates()

        executed = 0
        suggested = 0
        blocked = 0
        results = []

        for cand in candidates[:20]:
            outcome = await self._try_execute(cand)
            outcome_kind = outcome["decision"]

            decision_logger.log(
                symbol=cand["symbol"],
                timeframe=cand["timeframe"],
                action=outcome_kind,
                strategy=cand["strategy"],
                score=cand["score"],
                confidence=float(cand["prediction"].get("confidence", 0)),
                reason=outcome.get("reason", ""),
                context={
                    "score_components": cand["components"],
                    "regime": cand["regime"],
                    "bandit_arm": cand.get("bandit_arm"),
                },
                executed=(outcome_kind == "EXECUTED"),
                order_id=(outcome.get("order", {}) or {}).get("order_id"),
            )

            if outcome_kind == "EXECUTED":
                executed += 1
            elif outcome_kind == "SUGGESTED":
                suggested += 1
            elif outcome_kind == "BLOCKED":
                blocked += 1

            results.append(
                {
                    "symbol": cand["symbol"],
                    "outcome": outcome_kind,
                    "reason": outcome.get("reason"),
                }
            )

            if executed >= 5:
                break

        return {
            "status": "ok",
            "candidates_evaluated": len(candidates),
            "executed": executed,
            "suggested": suggested,
            "blocked": blocked,
            "results": results,
        }

    async def _loop(self):
        interval = self.cfg.loop_interval()
        logger.info(f"Agent loop started (interval={interval}s)")
        while self._running:
            try:
                await self.run_once()
            except Exception as e:
                logger.error(f"agent loop error: {e}")
            await asyncio.sleep(interval)

    def start(self):
        if self._task and not self._task.done():
            return
        self._running = True
        self._task = asyncio.create_task(self._loop())
        logger.info("Agent core started")

    def stop(self):
        self._running = False
        logger.info("Agent core stopping")

    def _get_agent_equity(self) -> float:
        try:
            positions = portfolio_manager.get_positions("agent")
            live_prices = {}
            for p in positions:
                sym = p["symbol"]
                df = feature_store.get_latest(sym, "day", rows=1)
                if not df.is_empty() and "close" in df.columns:
                    live_prices[sym] = float(df["close"][0])
                else:
                    live_prices[sym] = float(p.get("avg_price", 0.0))
            snap = portfolio_manager.snapshot("agent", live_prices)
            return float(snap.get("equity", 100000.0))
        except Exception as e:
            logger.debug(f"Equity fetch fallback: {e}")
            return float(portfolio_manager.get_cash("agent"))


agent_core = AgentCore()
