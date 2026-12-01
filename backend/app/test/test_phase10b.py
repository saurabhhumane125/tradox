from app.agent.position_sizer import position_sizer
from app.agent.regime_detector import regime_detector
from app.agent.scorer import opportunity_scorer
from app.agent.sector_guard import sector_guard
from app.agent.strategy.strategy_selector import strategy_selector
from app.agent.trailing_sl import trailing_sl_manager

# Regime
r = regime_detector.detect("RELIANCE", "day")
print(f"RELIANCE day regime: {r}")

# Strategy selector
strats = strategy_selector.select(r["regime"])
print(f"Selected strategies: {[s.name for s in strats]}")

# Sizer
sz = position_sizer.calculate(price=1300, stop_loss=1250)
print(f"Sizer: {sz}")

# Sector guard
ok, msg = sector_guard.check("TCS")
print(f"Sector guard TCS: {ok} · {msg}")

# Trailing SL (no position yet → should say not eligible)
trail = trailing_sl_manager.update_position("agent", "RELIANCE", 1400)
print(f"Trailing SL: {trail}")

# Scorer sample
sample_pred = {
    "direction": {"up": 65, "sideways": 20, "down": 15},
    "confidence": 68,
    "predicted_return_pct": 1.2,
    "risk_reward": 2.1,
}
strat_result = {"signal": "BUY", "score": 0.7, "reason": "test", "atr": 15}
score = opportunity_scorer.score(strat_result, sample_pred, "day", 0.2, 15, 1300)
print(f"Score: {score}")
