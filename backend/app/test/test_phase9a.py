from app.paper_engine.config import get_paper_config
from app.paper_engine.cost_simulator import cost_simulator
from app.paper_engine.execution_simulator import execution_simulator
from app.paper_engine.storage import paper_storage

cfg = get_paper_config()
print(f"Manual capital: {cfg.initial_cash('manual')}")
print(f"Agent capital: {cfg.initial_cash('agent')}")
print(f"Agent trading enabled: {cfg.agent_enabled()}")

buy_cost = cost_simulator.calculate("buy", 50000)
sell_cost = cost_simulator.calculate("sell", 50000)
print(f"Buy cost on ₹50k: ₹{buy_cost:.2f}")
print(f"Sell cost on ₹50k: ₹{sell_cost:.2f}")

buy_px = execution_simulator.apply_slippage("buy", 1000)
sell_px = execution_simulator.apply_slippage("sell", 1000)
print(f"Slippage buy @1000: {buy_px}")
print(f"Slippage sell @1000: {sell_px}")

conn = paper_storage.get_conn()
tables = conn.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()
print(f"Tables: {[t['name'] for t in tables]}")
conn.close()
