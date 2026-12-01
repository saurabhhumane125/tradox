from pathlib import Path

import yaml
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.agent.agent_core import agent_core
from app.agent.config import get_agent_config
from app.agent.decision_logger import decision_logger
from app.agent.gate_check import gate_check
from app.agent.kill_switch import kill_switch
from app.agent.storage import agent_storage
from app.core.config import load_yaml_config
from app.paper_engine.order_manager import order_manager

router = APIRouter()

CONFIG_PATH = Path("D:/tradox/configs/agent_config.yaml")


def _save_agent_config(new_cfg: dict):
    with open(CONFIG_PATH, "w") as f:
        yaml.safe_dump(new_cfg, f, sort_keys=False)


class ModeUpdate(BaseModel):
    mode: str  # paper | semi-auto | full-auto


class EnableUpdate(BaseModel):
    enabled: bool


class SuggestionAction(BaseModel):
    approve: bool


@router.get("/status")
async def agent_status():
    cfg = get_agent_config()
    return {
        "enabled": cfg.enabled(),
        "mode": cfg.mode(),
        "kill_switch": kill_switch.is_active(),
        "active_timeframes": cfg.active_timeframes(),
    }


@router.post("/enable")
async def enable_agent(payload: EnableUpdate):
    cfg = load_yaml_config("agent_config.yaml")
    cfg["agent"]["enabled"] = payload.enabled
    _save_agent_config(cfg)
    get_agent_config.cache_clear()
    return {"enabled": payload.enabled}


@router.post("/mode")
async def set_mode(payload: ModeUpdate):
    if payload.mode not in ("paper", "semi-auto", "full-auto"):
        raise HTTPException(400, "Invalid mode")
    cfg = load_yaml_config("agent_config.yaml")
    cfg["agent"]["mode"] = payload.mode
    _save_agent_config(cfg)
    get_agent_config.cache_clear()
    return {"mode": payload.mode}


@router.post("/kill/activate")
async def kill_activate(emergency_close: bool = False):
    return kill_switch.activate(emergency_close=emergency_close)


@router.post("/kill/reset")
async def kill_reset():
    return kill_switch.reset()


@router.post("/run-once")
async def run_once():
    return await agent_core.run_once()


@router.post("/loop/start")
async def loop_start():
    agent_core.start()
    return {"running": True}


@router.post("/loop/stop")
async def loop_stop():
    agent_core.stop()
    return {"running": False}


@router.get("/decisions")
async def get_decisions(limit: int = 100):
    return {"decisions": decision_logger.get_recent(limit)}


@router.get("/decisions/{symbol}")
async def get_decisions_symbol(symbol: str, limit: int = 50):
    return {"decisions": decision_logger.get_by_symbol(symbol, limit)}


@router.get("/suggestions")
async def get_suggestions():
    conn = agent_storage.get_conn()
    rows = conn.execute(
        "SELECT * FROM suggestions WHERE status='PENDING' ORDER BY created_at DESC LIMIT 100"
    ).fetchall()
    conn.close()
    return {"suggestions": [dict(r) for r in rows]}


@router.post("/suggestions/{sid}")
async def act_suggestion(sid: int, payload: SuggestionAction):
    conn = agent_storage.get_conn()
    row = conn.execute("SELECT * FROM suggestions WHERE id=?", (sid,)).fetchone()
    if not row:
        conn.close()
        raise HTTPException(404, "Not found")
    if row["status"] != "PENDING":
        conn.close()
        raise HTTPException(400, f"Already {row['status']}")

    if payload.approve:
        result = order_manager.place_order(
            portfolio="agent",
            symbol=row["symbol"],
            side=row["side"],
            quantity=row["quantity"],
            order_type="market",
            stop_loss=row["stop_loss"],
            target_price=row["target_price"],
            skip_market_hours=True,
        )
        status = "APPROVED" if result["status"] in ("FILLED", "PARTIAL") else "FAILED"
    else:
        result = {"status": "REJECTED_BY_USER"}
        status = "REJECTED"

    conn.execute(
        "UPDATE suggestions SET status=?, resolved_at=datetime('now') WHERE id=?",
        (status, sid),
    )
    conn.commit()
    conn.close()
    return {"status": status, "result": result}


@router.get("/gate-check")
async def get_gate_check():
    return gate_check.evaluate()
