from app.agent.config import get_agent_config
from app.data_engine.storage.options_store import options_store
from app.feature_engine.feature_store import feature_store


class RegimeDetector:
    """
    Multi-signal regime detection:
      - ADX (trend strength)
      - EMA slope (trend direction)
      - ATR ratio (realized vol)
      - Options ATM IV (implied vol, when available)
    Returns: TRENDING_UP / TRENDING_DOWN / RANGING / HIGH_VOL / LOW_VOL / MIXED
    """

    IV_HIGH = 30
    IV_LOW = 15

    def __init__(self):
        self.cfg = get_agent_config()

    def _iv_state(self, symbol: str) -> str | None:
        try:
            snap = options_store.get_latest_snapshot(symbol)
            if not snap:
                return None
            iv = snap.get("atm_iv")
            if not iv:
                return None
            if iv >= self.IV_HIGH:
                return "HIGH_VOL"
            if iv <= self.IV_LOW:
                return "LOW_VOL"
        except Exception:
            return None
        return None

    def detect(self, symbol: str, timeframe: str) -> dict:
        r = self.cfg.regime()
        df = feature_store.get_latest(symbol, timeframe, rows=1)

        if df.is_empty():
            return {"regime": "UNKNOWN", "confidence": 0.0, "signals": []}

        row = df.to_dicts()[0]
        adx = float(row.get("adx") or 0)
        di_plus = float(row.get("di_plus") or 0)
        di_minus = float(row.get("di_minus") or 0)
        atr_ratio = float(row.get("atr_ratio") or 0)
        ema9 = float(row.get("ema_9") or 0)
        ema21 = float(row.get("ema_21") or 0)
        close = float(row.get("close") or 0)

        signals = []

        if adx >= r["adx_trending_min"]:
            signals.append("TRENDING_UP" if di_plus > di_minus else "TRENDING_DOWN")
        elif adx <= r["adx_ranging_max"]:
            signals.append("RANGING")

        if ema9 > 0 and ema21 > 0:
            if ema9 > ema21 and close > ema9:
                signals.append("TRENDING_UP")
            elif ema9 < ema21 and close < ema9:
                signals.append("TRENDING_DOWN")

        if atr_ratio >= r["atr_high_ratio"]:
            signals.append("HIGH_VOL")
        elif atr_ratio <= r["atr_low_ratio"]:
            signals.append("LOW_VOL")

        iv_sig = self._iv_state(symbol)
        if iv_sig:
            signals.append(iv_sig)

        required = int(r["confirmation_indicators_required"])
        counts = {}
        for s in signals:
            counts[s] = counts.get(s, 0) + 1

        best_regime = "MIXED"
        best_count = 0
        for reg, cnt in counts.items():
            if cnt >= required and cnt > best_count:
                best_regime = reg
                best_count = cnt

        confidence = min(1.0, best_count / max(required, 1) * 0.5)

        return {
            "regime": best_regime,
            "confidence": round(confidence, 2),
            "signals": signals,
            "adx": round(adx, 2),
            "atr_ratio": round(atr_ratio, 4),
            "iv_state": iv_sig,
        }


regime_detector = RegimeDetector()
