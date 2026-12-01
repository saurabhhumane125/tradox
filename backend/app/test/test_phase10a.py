from app.agent.config import get_agent_config
from app.agent.decision_logger import decision_logger
from app.agent.kill_switch import kill_switch
from app.agent.safety_rails import safety_rails

cfg = get_agent_config()
print(f"Agent enabled: {cfg.enabled()}")
print(f"Mode: {cfg.mode()}")
print(f"Timeframes: {cfg.active_timeframes()}")

# Kill switch
print("\nKill switch state:", kill_switch.is_active())
kill_switch.activate()
print("After activate:", kill_switch.is_active())
kill_switch.reset()
print("After reset:", kill_switch.is_active())

# Preflight (agent disabled → should fail)
ok, msg = safety_rails.preflight("RELIANCE", 5000, skip_market_hours=True)
print(f"\nPreflight (agent disabled): ok={ok} msg={msg}")

# Log a decision
did = decision_logger.log(
    symbol="RELIANCE",
    timeframe="day",
    action="EVALUATE",
    strategy="momentum",
    score=0.75,
    confidence=0.62,
    reason="Test decision",
    context={"foo": "bar"},
    executed=False,
)
print(f"\nLogged decision id: {did}")

recent = decision_logger.get_recent(5)
print(f"Recent decisions: {len(recent)}")

# Cooldown
safety_rails.set_symbol_cooldown("RELIANCE")
ok, msg = safety_rails.check_symbol_cooldown("RELIANCE")
print(f"Symbol cooldown: ok={ok} msg={msg}")
