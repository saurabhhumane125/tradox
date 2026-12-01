from pathlib import Path
from typing import Optional

import yaml
from fastapi import APIRouter, HTTPException
from pydantic import BaseModel

from app.live_engine.broker_reconcile import broker_reconciler
from app.live_engine.config import get_live_config
from app.live_engine.failure_handler import failure_handler
from app.live_engine.order_placer import live_order_placer
from app.live_engine.position_sync import position_sync
from app.live_engine.storage import live_storage
from app.live_engine.token_manager import token_manager

router = APIRouter()
CFG_PATH = Path("D:/tradox/configs/live_config.yaml")


def _save(cfg: dict):
    with open(CFG_PATH, "w") as f:
        yaml.safe_dump(cfg, f, sort_keys=False)


class LiveToggle(BaseModel):
    enabled: bool


class DryRunToggle(BaseModel):
    dry_run: bool


class ExecutionModeUpdate(BaseModel):
    mode: str  # paper | live


class LiveOrderRequest(BaseModel):
    ledger: str = "live"
    symbol: str
    side: str
    quantity: int
    order_type: str = "MARKET"
    price: Optional[float] = None
    stop_loss: Optional[float] = None
    target_price: Optional[float] = None
    confirmed_by_user: bool = False


@router.get("/status")
async def live_status():
    cfg = get_live_config()
    return {
        "enabled": cfg.enabled(),
        "dry_run": cfg.dry_run(),
        "execution_mode": cfg.execution_mode(),
        "token": token_manager.status(),
        "max_live_capital": cfg.max_live_capital(),
        "max_order_value": cfg.max_order_value(),
    }


@router.post("/enable")
async def toggle_live(payload: LiveToggle):
    cfg = yaml.safe_load(open(CFG_PATH))
    cfg["live"]["enabled"] = payload.enabled
    _save(cfg)
    get_live_config.cache_clear()
    return {"enabled": payload.enabled}


@router.post("/dry-run")
async def toggle_dry_run(payload: DryRunToggle):
    cfg = yaml.safe_load(open(CFG_PATH))
    cfg["live"]["dry_run"] = payload.dry_run
    _save(cfg)
    get_live_config.cache_clear()
    return {"dry_run": payload.dry_run}


@router.post("/mode")
async def set_mode(payload: ExecutionModeUpdate):
    if payload.mode not in ("paper", "live"):
        raise HTTPException(400, "Invalid mode")
    cfg = yaml.safe_load(open(CFG_PATH))
    cfg["live"]["execution_mode"] = payload.mode
    _save(cfg)
    get_live_config.cache_clear()
    return {"execution_mode": payload.mode}


@router.post("/order")
async def place_order(req: LiveOrderRequest):
    result = await live_order_placer.place(
        ledger=req.ledger,
        symbol=req.symbol,
        side=req.side,
        quantity=req.quantity,
        order_type=req.order_type,
        price=req.price,
        stop_loss=req.stop_loss,
        target_price=req.target_price,
        confirmed_by_user=req.confirmed_by_user,
    )
    if result["status"] == "rejected":
        raise HTTPException(400, result.get("reason", "rejected"))
    return result


@router.post("/order/{broker_order_id}/cancel")
async def cancel_order(broker_order_id: str):
    return await live_order_placer.cancel(broker_order_id)


@router.get("/orders")
async def list_orders(limit: int = 100):
    conn = live_storage.get_conn()
    rows = conn.execute(
        "SELECT * FROM live_orders ORDER BY created_at DESC LIMIT ?",
        (limit,),
    ).fetchall()
    conn.close()
    return {"orders": [dict(r) for r in rows]}


@router.get("/positions")
async def list_positions():
    conn = live_storage.get_conn()
    rows = conn.execute(
        "SELECT * FROM live_positions ORDER BY updated_at DESC"
    ).fetchall()
    conn.close()
    return {"positions": [dict(r) for r in rows]}


@router.post("/sync/positions")
async def force_sync_positions():
    return await position_sync.sync_positions()


@router.post("/sync/orders")
async def force_sync_orders():
    return await position_sync.sync_orders()


@router.get("/reconcile")
async def reconcile():
    return broker_reconciler.diff()


@router.post("/probe")
async def probe():
    ok = await failure_handler.probe()
    return {"healthy": ok}


@router.get("/reconcile-log")
async def reconcile_log(limit: int = 50):
    conn = live_storage.get_conn()
    rows = conn.execute(
        "SELECT * FROM reconcile_log ORDER BY run_at DESC LIMIT ?", (limit,)
    ).fetchall()
    conn.close()
    return {"log": [dict(r) for r in rows]}
