from app.core.logger import setup_logger
from app.paper_engine.performance_tracker import performance_tracker

logger = setup_logger(__name__)


class KellyCalculator:
    """
    Quarter-Kelly position sizing.
    f* = (b*p - q) / b
      b = avg_win / |avg_loss|
      p = win_rate
      q = 1 - p
    Uses agent portfolio history. Falls back to conservative 2% if <30 trades.
    """

    QUARTER = 0.25
    FLOOR = 0.005  # 0.5%
    CEILING = 0.03  # 3%
    MIN_TRADES = 30
    FALLBACK = 0.02  # 2%

    def calculate(self, portfolio: str = "agent") -> dict:
        try:
            summary = performance_tracker.summary(portfolio)
            n = int(summary.get("total_trades", 0))
            if n < self.MIN_TRADES:
                return {
                    "fraction": self.FALLBACK,
                    "reason": f"insufficient history ({n}<{self.MIN_TRADES})",
                    "kelly_raw": None,
                }
            p = float(summary.get("win_rate", 0))
            avg_win = float(summary.get("avg_win", 0))
            avg_loss = abs(float(summary.get("avg_loss", 0)))
            if avg_loss <= 0 or p <= 0 or avg_win <= 0:
                return {
                    "fraction": self.FALLBACK,
                    "reason": "invalid stats",
                    "kelly_raw": None,
                }

            b = avg_win / avg_loss
            q = 1 - p
            kelly = (b * p - q) / b

            if kelly <= 0:
                return {
                    "fraction": self.FLOOR,
                    "reason": f"negative edge (kelly={kelly:.3f})",
                    "kelly_raw": kelly,
                }

            fraction = kelly * self.QUARTER
            fraction = max(self.FLOOR, min(self.CEILING, fraction))
            return {
                "fraction": round(fraction, 4),
                "kelly_raw": round(kelly, 4),
                "b": round(b, 3),
                "p": round(p, 3),
                "trades": n,
                "reason": "kelly",
            }
        except Exception as e:
            logger.warning(f"kelly calc failed: {e}")
            return {
                "fraction": self.FALLBACK,
                "reason": f"error:{e}",
                "kelly_raw": None,
            }


kelly_calculator = KellyCalculator()
