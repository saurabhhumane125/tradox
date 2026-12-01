import asyncio
from pathlib import Path

import yaml
from app.agent.agent_core import agent_core
from app.agent.config import get_agent_config
from app.agent.gate_check import gate_check
from app.core.config import load_yaml_config

# Temporarily enable agent for test
cfg_path = Path("D:/tradox/configs/agent_config.yaml")
cfg = load_yaml_config("agent_config.yaml")
cfg["agent"]["enabled"] = True
cfg["agent"]["mode"] = "paper"
with open(cfg_path, "w") as f:
    yaml.safe_dump(cfg, f, sort_keys=False)
get_agent_config.cache_clear()


async def main():
    print("Running agent once...")
    result = await agent_core.run_once()
    print("Result:", result)

    print("\nGate check:")
    print(gate_check.evaluate())


asyncio.run(main())

# Disable after test
cfg["agent"]["enabled"] = False
with open(cfg_path, "w") as f:
    yaml.safe_dump(cfg, f, sort_keys=False)
