from app.paper_engine.order_manager import order_manager
from app.paper_engine.portfolio import portfolio_manager

# Init portfolios
portfolio_manager.ensure("manual")
portfolio_manager.ensure("agent")

print("Manual snapshot:", portfolio_manager.snapshot("manual", {}))

# Try BUY (skip market hours for dev testing)
result = order_manager.place_order(
    portfolio="manual",
    symbol="RELIANCE",
    side="BUY",
    quantity=5,
    order_type="market",
    stop_loss=1250,
    target_price=1340,
    skip_market_hours=True,
)
print("BUY result:", result)

# Snapshot after buy
snap = portfolio_manager.snapshot("manual", {"RELIANCE": 1300})
print(
    "After BUY equity:",
    snap["equity"],
    "cash:",
    snap["cash"],
    "positions:",
    len(snap["positions"]),
)

# Try SELL to close
result = order_manager.place_order(
    portfolio="manual",
    symbol="RELIANCE",
    side="SELL",
    quantity=5,
    order_type="market",
    skip_market_hours=True,
)
print("SELL result:", result)

snap = portfolio_manager.snapshot("manual", {})
print("After SELL cash:", snap["cash"], "realized:", snap["realized_pnl"])

# Test agent lock
result = order_manager.place_order(
    portfolio="agent",
    symbol="TCS",
    side="BUY",
    quantity=1,
    skip_market_hours=True,
)
print("Agent BUY (should reject):", result)
