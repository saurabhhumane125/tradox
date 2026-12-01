# backend/app/agent/strategy/contextual_bandit.py
"""
Phase 19 — LinUCB Contextual Bandit for Dynamic Strategy Selection.
Pure NumPy. Zero external deps. Online learning.
Arms: MOMENTUM | MEAN_REVERSION | MACRO_DEFENSIVE | BREAKOUT_VOLATILITY
"""

import json
import sqlite3
from datetime import datetime
from pathlib import Path

import numpy as np

from app.core.config import get_settings, load_yaml_config
from app.core.logger import setup_logger

logger = setup_logger(__name__)

ARM_NAMES = [
    "MOMENTUM",
    "MEAN_REVERSION",
    "MACRO_DEFENSIVE",
    "BREAKOUT_VOLATILITY",
]

# Brain weight profiles per arm (LGBM, GRU, FinBERT, FII, Macro, Microstructure)
ARM_BRAIN_WEIGHTS = {
    "MOMENTUM": [0.40, 0.30, 0.05, 0.15, 0.05, 0.05],
    "MEAN_REVERSION": [0.25, 0.10, 0.30, 0.10, 0.10, 0.15],
    "MACRO_DEFENSIVE": [0.15, 0.05, 0.10, 0.30, 0.35, 0.05],
    "BREAKOUT_VOLATILITY": [0.25, 0.35, 0.10, 0.10, 0.05, 0.15],
}

BRAIN_LABELS = ["LightGBM", "GRU", "FinBERT", "FII_Flow", "Macro", "Microstructure"]


class LinUCBBandit:
    """
    Linear Upper Confidence Bound (LinUCB) with disjoint linear models.
    Context dim d, K arms. O(d²) per update, O(d) per select.
    """

    def __init__(self, context_dim: int = 8, alpha: float = 1.5, lam: float = 0.1):
        cfg = (
            load_yaml_config("agent_config.yaml")
            if Path("D:/tradox/configs/agent_config.yaml").exists()
            else {}
        )
        bandit_cfg = cfg.get("bandit", {})
        self.context_dim = bandit_cfg.get("context_dim", context_dim)
        self.alpha = bandit_cfg.get("alpha", alpha)
        self.lam = bandit_cfg.get("lambda", lam)
        self.n_arms = len(ARM_NAMES)

        self.db_path = Path(get_settings().sqlite_db_path).parent / "bandit_state.db"
        self._init_db()
        self._load_state()

    def _init_db(self):
        conn = sqlite3.connect(self.db_path)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS bandit_state (
                arm TEXT PRIMARY KEY,
                A_json TEXT NOT NULL,
                b_json TEXT NOT NULL,
                total_pulls INTEGER DEFAULT 0,
                total_reward REAL DEFAULT 0.0
            );
        """)
        conn.execute("""
            CREATE TABLE IF NOT EXISTS bandit_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                timestamp TEXT,
                context_json TEXT,
                selected_arm TEXT,
                reward REAL,
                ucb_scores TEXT
            );
        """)
        conn.commit()
        conn.close()

    def _load_state(self):
        d = self.context_dim
        self.A: dict[str, np.ndarray] = {}
        self.b: dict[str, np.ndarray] = {}
        self.pulls: dict[str, int] = {}
        self.total_reward: dict[str, float] = {}

        conn = sqlite3.connect(self.db_path)
        conn.row_factory = sqlite3.Row
        rows = conn.execute("SELECT * FROM bandit_state").fetchall()
        conn.close()

        for arm in ARM_NAMES:
            existing = next((r for r in rows if r["arm"] == arm), None)
            if existing:
                self.A[arm] = np.array(json.loads(existing["A_json"]), dtype=np.float64)
                self.b[arm] = np.array(json.loads(existing["b_json"]), dtype=np.float64)
                self.pulls[arm] = int(existing["total_pulls"])
                self.total_reward[arm] = float(existing["total_reward"])
            else:
                self.A[arm] = self.lam * np.eye(d, dtype=np.float64)
                self.b[arm] = np.zeros(d, dtype=np.float64)
                self.pulls[arm] = 0
                self.total_reward[arm] = 0.0

    def _save_state(self):
        conn = sqlite3.connect(self.db_path)
        for arm in ARM_NAMES:
            conn.execute(
                """
                INSERT OR REPLACE INTO bandit_state (arm, A_json, b_json, total_pulls, total_reward)
                VALUES (?, ?, ?, ?, ?)
            """,
                (
                    arm,
                    json.dumps(self.A[arm].tolist()),
                    json.dumps(self.b[arm].tolist()),
                    self.pulls[arm],
                    self.total_reward[arm],
                ),
            )
        conn.commit()
        conn.close()

    def build_context(self, features: dict) -> np.ndarray:
        """
        Build real-time context vector from live features.
        All values normalized to [-1, 1] range.
        """
        macro_bias = float(features.get("macro_bias_score", 0.0))
        vix = float(features.get("vix", 15.0))
        vix_norm = max(-1.0, min(1.0, (vix - 15.0) / 10.0))
        adx = float(features.get("adx", 20.0))
        adx_norm = max(-1.0, min(1.0, (adx - 25.0) / 15.0))
        fii_net = float(features.get("fii_cash_net_r1", 0.0))
        fii_norm = max(-1.0, min(1.0, fii_net / 5000.0))
        atr_ratio = float(features.get("atr_ratio", 0.02))
        vol_norm = max(-1.0, min(1.0, (atr_ratio - 0.02) / 0.02))
        usdinr_chg = float(features.get("usdinr_change_pct", 0.0))
        usdinr_norm = max(-1.0, min(1.0, usdinr_chg / 0.5))
        breadth = float(features.get("market_breadth", 0.5))
        breadth_norm = max(-1.0, min(1.0, (breadth - 0.5) * 4.0))
        hour = float(features.get("hour_of_day", 12))
        hour_norm = max(-1.0, min(1.0, (hour - 12.0) / 4.0))

        ctx = np.array(
            [
                macro_bias,
                vix_norm,
                adx_norm,
                fii_norm,
                vol_norm,
                usdinr_norm,
                breadth_norm,
                hour_norm,
            ],
            dtype=np.float64,
        )

        # Pad/truncate to context_dim
        if len(ctx) < self.context_dim:
            ctx = np.pad(ctx, (0, self.context_dim - len(ctx)))
        return ctx[: self.context_dim]

    def select_arm(self, context: np.ndarray) -> tuple[str, dict]:
        """
        Select best arm using LinUCB.
        Returns: (arm_name, {arm: ucb_score})
        """
        x = context.reshape(-1, 1)
        ucb_scores = {}

        for arm in ARM_NAMES:
            A_inv = np.linalg.inv(self.A[arm])
            theta = A_inv @ self.b[arm]
            exploitation = float(x.T @ theta)
            exploration = self.alpha * float(np.sqrt(x.T @ A_inv @ x))
            ucb = exploitation + exploration
            ucb_scores[arm] = round(ucb, 4)

        best_arm = max(ucb_scores.keys(), key=lambda k: ucb_scores[k])
        return best_arm, ucb_scores

    def update(self, arm: str, context: np.ndarray, reward: float):
        """
        Online update after observing reward.
        reward: risk-adjusted PnL normalized to [-1, 1].
        """
        x = context.reshape(-1, 1)
        self.A[arm] += x @ x.T
        self.b[arm] += reward * x.flatten()
        self.pulls[arm] += 1
        self.total_reward[arm] += reward
        self._save_state()

        logger.debug(
            f"Bandit update: arm={arm}, reward={reward:.3f}, pulls={self.pulls[arm]}"
        )

    def log_decision(
        self, context: np.ndarray, arm: str, reward: float, ucb_scores: dict
    ):
        conn = sqlite3.connect(self.db_path)
        conn.execute(
            """
            INSERT INTO bandit_log (timestamp, context_json, selected_arm, reward, ucb_scores)
            VALUES (?, ?, ?, ?, ?)
        """,
            (
                datetime.utcnow().isoformat(),
                json.dumps(context.tolist()),
                arm,
                reward,
                json.dumps(ucb_scores),
            ),
        )
        conn.commit()
        conn.close()

    def get_brain_weights(self, arm: str) -> dict:
        """Return brain weight dict for selected arm."""
        weights = ARM_BRAIN_WEIGHTS.get(arm, ARM_BRAIN_WEIGHTS["MOMENTUM"])
        return dict(zip(BRAIN_LABELS, weights))

    def get_stats(self) -> dict:
        stats = {}
        for arm in ARM_NAMES:
            avg = (
                self.total_reward[arm] / self.pulls[arm] if self.pulls[arm] > 0 else 0.0
            )
            stats[arm] = {
                "pulls": self.pulls[arm],
                "avg_reward": round(avg, 4),
                "total_reward": round(self.total_reward[arm], 4),
            }
        return stats


bandit = LinUCBBandit()
