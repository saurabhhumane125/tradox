# backend/app/agent/strategy/dynamic_brain_selector.py
"""
Phase 19 — Dynamic Brain Weight Selector.
Integrates LinUCB bandit with live prediction pipeline.
Selects optimal brain combination per trade in real-time.
"""

from datetime import datetime

import numpy as np
import pytz

from app.agent.strategy.contextual_bandit import bandit
from app.core.logger import setup_logger
from app.data_engine.alternative.global_macro import global_macro

logger = setup_logger(__name__)
IST = pytz.timezone("Asia/Kolkata")


class DynamicBrainSelector:
    def __init__(self):
        self.bandit = bandit
        self._last_arm: str | None = None
        self._last_context: np.ndarray | None = None

    def _gather_live_context(self, symbol_features: dict) -> dict:
        def _sf(key: str, default: float) -> float:
            v = symbol_features.get(key)
            return float(v) if v is not None else default

        macro = global_macro.get_latest_regime()
        details = macro.get("details", {})

        vix_val = float(details.get("VIX", {}).get("value", 15.0) or 15.0)
        usdinr_chg = float(details.get("USDINR", {}).get("change_pct", 0.0) or 0.0)

        now = datetime.now(IST)
        return {
            "macro_bias_score": float(macro.get("macro_bias_score", 0.0) or 0.0),
            "vix": vix_val,
            "adx": _sf("adx", 20.0),
            "fii_cash_net_r1": _sf("fii_cash_net_r1", 0.0),
            "atr_ratio": _sf("atr_ratio", 0.02),
            "usdinr_change_pct": usdinr_chg,
            "market_breadth": _sf("market_breadth", 0.5),
            "hour_of_day": now.hour + now.minute / 60.0,
        }

    def select_strategy(self, symbol_features: dict) -> dict:
        """
        Real-time strategy selection per trade opportunity.
        Returns: {arm, brain_weights, ucb_scores, context}
        """
        ctx_dict = self._gather_live_context(symbol_features)
        context = self.bandit.build_context(ctx_dict)
        arm, ucb_scores = self.bandit.select_arm(context)

        self._last_arm = arm
        self._last_context = context

        brain_weights = self.bandit.get_brain_weights(arm)

        logger.info(
            f"Bandit selected: {arm} | UCB: {ucb_scores} | "
            f"Macro: {ctx_dict['macro_bias_score']:.2f} | "
            f"VIX: {ctx_dict['vix']:.1f}"
        )

        return {
            "arm": arm,
            "brain_weights": brain_weights,
            "ucb_scores": ucb_scores,
            "context": ctx_dict,
        }

    def record_outcome(self, pnl: float, atr: float):
        """
        Record trade outcome for online learning.
        Reward = tanh(pnl / (atr * 3)) → normalized to [-1, 1].
        """
        if self._last_arm is None or self._last_context is None:
            return

        risk_unit = max(atr * 3.0, 1.0)
        raw_reward = pnl / risk_unit
        reward = float(np.tanh(raw_reward))

        self.bandit.update(self._last_arm, self._last_context, reward)
        self.bandit.log_decision(self._last_context, self._last_arm, reward, {})

        logger.info(
            f"Bandit reward: arm={self._last_arm}, pnl={pnl:.2f}, reward={reward:.3f}"
        )

        self._last_arm = None
        self._last_context = None

    def get_current_weights(self) -> dict:
        if self._last_arm:
            return self.bandit.get_brain_weights(self._last_arm)
        return dict(
            zip(
                ["LightGBM", "GRU", "FinBERT", "FII_Flow", "Macro", "Microstructure"],
                [0.35, 0.25, 0.10, 0.15, 0.10, 0.05],
            )
        )


dynamic_brain_selector = DynamicBrainSelector()
