from app.agent.regime_detector import regime_detector
from app.core.logger import setup_logger
from app.feature_engine.feature_store import feature_store

logger = setup_logger(__name__)


class MultiTFConfluence:
    """
    Higher-TF alignment gate.
    Rule: signal on TF-X requires no strong opposing signal on higher TFs.
    Ladder: 1m → 5m → 15m → 30m → day
    """

    LADDER = ["1minute", "5minute", "15minute", "30minute", "day"]

    def _higher_tfs(self, tf: str) -> list[str]:
        if tf not in self.LADDER:
            return []
        idx = self.LADDER.index(tf)
        return self.LADDER[idx + 1 :]

    def _tf_direction(self, symbol: str, tf: str) -> str:
        """UP / DOWN / FLAT from latest features (EMA9 vs EMA21 + close position)."""
        df = feature_store.get_latest(symbol, tf, rows=1)
        if df.is_empty():
            return "UNKNOWN"
        row = df.to_dicts()[0]
        ema9 = float(row.get("ema_9") or 0)
        ema21 = float(row.get("ema_21") or 0)
        close = float(row.get("close") or 0)
        if not (ema9 and ema21 and close):
            return "UNKNOWN"
        if ema9 > ema21 and close > ema9:
            return "UP"
        if ema9 < ema21 and close < ema9:
            return "DOWN"
        return "FLAT"

    def check(self, symbol: str, tf: str, signal: str) -> dict:
        """
        Returns {ok: bool, agree_count, oppose_count, higher_directions}.
        BLOCK if 2+ higher TFs oppose signal.
        """
        higher = self._higher_tfs(tf)
        if not higher:
            return {"ok": True, "reason": "top of ladder"}

        dirs = {h: self._tf_direction(symbol, h) for h in higher}
        target = "UP" if signal == "BUY" else "DOWN"
        opposite = "DOWN" if signal == "BUY" else "UP"

        agree = sum(1 for d in dirs.values() if d == target)
        oppose = sum(1 for d in dirs.values() if d == opposite)

        if oppose >= 2:
            return {
                "ok": False,
                "reason": f"{oppose} higher TFs oppose ({dirs})",
                "higher_directions": dirs,
                "agree": agree,
                "oppose": oppose,
            }

        # Extra macro check: NIFTY regime as market filter
        try:
            nifty_reg = regime_detector.detect("NIFTY", "day")
            if signal == "BUY" and nifty_reg.get("regime") == "TRENDING_DOWN":
                return {
                    "ok": False,
                    "reason": "NIFTY macro trending DOWN, no longs",
                    "higher_directions": dirs,
                    "nifty_regime": nifty_reg.get("regime"),
                }
            if signal == "SELL" and nifty_reg.get("regime") == "TRENDING_UP":
                return {
                    "ok": False,
                    "reason": "NIFTY macro trending UP, no shorts",
                    "higher_directions": dirs,
                    "nifty_regime": nifty_reg.get("regime"),
                }
        except Exception:
            pass

        return {
            "ok": True,
            "higher_directions": dirs,
            "agree": agree,
            "oppose": oppose,
        }


multi_tf_confluence = MultiTFConfluence()
