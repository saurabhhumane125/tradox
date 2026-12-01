"""
Tradox Assistant — Tool Registry
Production-grade. Direct in-process calls (zero HTTP self-loop).
Handles sync/async transparently.
"""

import asyncio
from typing import Callable

from app.core.logger import setup_logger

logger = setup_logger(__name__)


def _run_async(coro):
    """Run an async coroutine from a sync context safely."""
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        return asyncio.run(coro)

    import concurrent.futures

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        return pool.submit(asyncio.run, coro).result()


def _safe(fn):
    """Decorator: catch tool errors, return dict."""

    def wrapper(*args, **kwargs):
        try:
            return fn(*args, **kwargs)
        except Exception as e:
            logger.error(f"tool {fn.__name__} error: {e}")
            return {"error": str(e), "tool": fn.__name__}

    wrapper.__name__ = fn.__name__
    return wrapper


# ═══════════════════ READ-ONLY TOOLS ═══════════════════


@_safe
def get_stock_prediction(symbol: str, timeframe: str = "day") -> dict:
    from app.prediction_engine.aggregator import prediction_aggregator

    return _run_async(prediction_aggregator.predict(symbol.upper(), timeframe))


@_safe
def get_stock_history(symbol: str, timeframe: str = "day", days: int = 30) -> dict:
    from app.data_engine.storage.sqlite_handler import SQLiteHandler

    db = SQLiteHandler()
    if timeframe == "day":
        df = _run_async(db.get_daily_candles(symbol.upper(), days))
    else:
        df = _run_async(db.get_intraday_candles(symbol.upper(), timeframe, days))
    if df.is_empty():
        return {"error": "no data", "symbol": symbol.upper()}
    return {
        "symbol": symbol.upper(),
        "timeframe": timeframe,
        "rows": df.height,
        "candles": df.tail(30).to_dicts(),
    }


@_safe
def get_stock_news(symbol: str, hours: int = 24) -> dict:
    from app.news_engine.news_db import news_db

    fetch_fn = getattr(
        news_db,
        "get_symbol_news",
        getattr(
            news_db,
            "get_news_by_symbol",
            getattr(news_db, "get_symbol_sentiment", None),
        ),
    )
    items = fetch_fn(symbol.upper(), hours=hours) if fetch_fn else []
    if isinstance(items, dict):
        items = [items]
    return {"symbol": symbol.upper(), "count": len(items), "items": items[:20]}


@_safe
def get_universe() -> dict:
    from app.core.config import get_stocks_config

    stocks = get_stocks_config()["universe"]["stocks"]
    return {
        "total": len(stocks),
        "sample_symbols": [s["symbol"] for s in stocks[:25]],
        "sectors": sorted(set(s.get("sector", "") for s in stocks)),
    }


@_safe
def get_recent_news(hours: int = 6) -> dict:
    from app.news_engine.news_db import news_db

    fetch_fn = getattr(
        news_db,
        "get_recent",
        getattr(news_db, "get_recent_news", getattr(news_db, "get_news", None)),
    )
    items = fetch_fn(hours=hours) if fetch_fn else []
    return {"count": len(items), "items": items[:15]}


@_safe
def get_screener_signals(timeframe: str = "day", signal: str = "BUY") -> dict:
    from app.core.config import get_stocks_config
    from app.prediction_engine.aggregator import prediction_aggregator

    stocks = get_stocks_config()["universe"]["stocks"][:30]
    signal = signal.upper()
    results = []

    async def _scan():
        out = []
        for s in stocks:
            try:
                p = await prediction_aggregator.predict(s["symbol"], timeframe)
                if p.get("signal") == signal:
                    out.append(
                        {
                            "symbol": s["symbol"],
                            "signal": p.get("signal"),
                            "confidence": p.get("confidence"),
                            "current_price": p.get("current_price"),
                            "target_price": p.get("target_price"),
                            "risk_reward": p.get("risk_reward"),
                        }
                    )
            except Exception:
                continue
        return out

    results = _run_async(_scan())
    return {
        "timeframe": timeframe,
        "signal": signal,
        "count": len(results),
        "results": results[:10],
    }


@_safe
def get_fii_dii_latest() -> dict:
    from app.data_engine.storage.fii_dii_store import fii_dii_store
    from app.feature_engine.features.institutional_flow import institutional_flow

    return {
        "latest": fii_dii_store.get_latest(),
        "signal": institutional_flow.latest_signal(),
    }


@_safe
def get_sector_rotation() -> dict:
    from app.data_engine.storage.sector_store import sector_store
    from app.feature_engine.features.sector_rotation import sector_rotation

    return {
        "sectors": sector_store.get_latest()[:12],
        "top_bottom": sector_rotation.top_bottom(),
    }


@_safe
def get_upcoming_events(days: int = 7) -> dict:
    from app.data_engine.storage.events_store import events_store

    events = events_store.get_upcoming(days=days)
    return {"days": days, "count": len(events), "events": events[:20]}


@_safe
def get_options_signal(symbol: str = "NIFTY") -> dict:
    from app.feature_engine.features.options_flow import options_flow

    return options_flow.latest_signal(symbol.upper())


@_safe
def get_paper_portfolio(portfolio: str = "manual") -> dict:
    from app.data_engine.storage.memory_buffer import memory_buffer
    from app.paper_engine.portfolio import portfolio_manager

    positions = portfolio_manager.get_positions(portfolio)
    prices = {}
    for p in positions:
        c = memory_buffer.get_current_candle(p["symbol"], "1minute")
        if c:
            prices[p["symbol"]] = float(c.close)
    return portfolio_manager.snapshot(portfolio, prices)


@_safe
def get_paper_performance(portfolio: str = "manual") -> dict:
    from app.paper_engine.performance_tracker import performance_tracker

    return performance_tracker.summary(portfolio)


@_safe
def get_agent_status() -> dict:
    from app.agent.config import get_agent_config
    from app.agent.kill_switch import kill_switch

    cfg = get_agent_config()
    return {
        "enabled": cfg.enabled(),
        "mode": cfg.mode(),
        "kill_switch_active": kill_switch.is_active(),
        "loop_interval_seconds": cfg.loop_interval(),
    }


@_safe
def get_agent_decisions(limit: int = 10) -> dict:
    from app.agent.decision_logger import decision_logger

    return {"limit": limit, "decisions": decision_logger.get_recent(limit=limit)}


@_safe
def get_tax_summary(portfolio: str = "manual") -> dict:
    from app.reports.tax_calculator import tax_calculator

    return tax_calculator.calculate(portfolio)


# ═══════════════════ DESTRUCTIVE TOOLS ═══════════════════


@_safe
def place_paper_order(
    portfolio: str = "manual",
    symbol: str = "",
    side: str = "BUY",
    quantity: int = 1,
    stop_loss: float | None = None,
    target_price: float | None = None,
) -> dict:
    from app.paper_engine.order_manager import order_manager

    return order_manager.place_order(
        portfolio=portfolio,
        symbol=symbol.upper(),
        side=side.upper(),
        quantity=int(quantity),
        order_type="market",
        stop_loss=stop_loss,
        target_price=target_price,
        skip_market_hours=True,
    )


@_safe
def close_paper_position(portfolio: str = "manual", symbol: str = "") -> dict:
    from app.paper_engine.order_manager import order_manager

    return order_manager.close_position_market(portfolio, symbol.upper())


@_safe
def activate_kill_switch() -> dict:
    from app.agent.kill_switch import kill_switch

    kill_switch.activate()
    return {"activated": True, "message": "Agent halted"}


@_safe
def reset_kill_switch() -> dict:
    from app.agent.kill_switch import kill_switch

    kill_switch.reset()
    return {"reset": True, "message": "Agent resumed"}


@_safe
def run_agent_once() -> dict:
    from app.agent.agent_core import agent_core

    return _run_async(agent_core.run_once())


# ═══════════════════ REGISTRY ═══════════════════

READ_TOOLS: dict[str, Callable] = {
    "get_stock_prediction": get_stock_prediction,
    "get_stock_history": get_stock_history,
    "get_stock_news": get_stock_news,
    "get_universe": get_universe,
    "get_recent_news": get_recent_news,
    "get_screener_signals": get_screener_signals,
    "get_fii_dii_latest": get_fii_dii_latest,
    "get_sector_rotation": get_sector_rotation,
    "get_upcoming_events": get_upcoming_events,
    "get_options_signal": get_options_signal,
    "get_paper_portfolio": get_paper_portfolio,
    "get_paper_performance": get_paper_performance,
    "get_agent_status": get_agent_status,
    "get_agent_decisions": get_agent_decisions,
    "get_tax_summary": get_tax_summary,
}

DESTRUCTIVE_TOOLS: dict[str, Callable] = {
    "place_paper_order": place_paper_order,
    "close_paper_position": close_paper_position,
    "activate_kill_switch": activate_kill_switch,
    "reset_kill_switch": reset_kill_switch,
    "run_agent_once": run_agent_once,
}

ALL_TOOLS = {**READ_TOOLS, **DESTRUCTIVE_TOOLS}


# ═══════════════════ OLLAMA FUNCTION-CALLING SCHEMAS ═══════════════════

TOOL_SCHEMAS: list[dict] = [
    {
        "type": "function",
        "function": {
            "name": "get_stock_prediction",
            "description": "AI prediction for a stock: direction, target price, confidence, risk-reward.",
            "parameters": {
                "type": "object",
                "properties": {
                    "symbol": {
                        "type": "string",
                        "description": "NSE symbol e.g. RELIANCE",
                    },
                    "timeframe": {
                        "type": "string",
                        "enum": ["1minute", "5minute", "15minute", "30minute", "day"],
                        "default": "day",
                    },
                },
                "required": ["symbol"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_stock_history",
            "description": "OHLCV price history for a stock.",
            "parameters": {
                "type": "object",
                "properties": {
                    "symbol": {"type": "string"},
                    "timeframe": {"type": "string", "default": "day"},
                    "days": {"type": "integer", "default": 30},
                },
                "required": ["symbol"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_stock_news",
            "description": "Recent verified news for a specific stock.",
            "parameters": {
                "type": "object",
                "properties": {
                    "symbol": {"type": "string"},
                    "hours": {"type": "integer", "default": 24},
                },
                "required": ["symbol"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_universe",
            "description": "List all tracked stocks with sectors.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_recent_news",
            "description": "Latest verified market news across all stocks.",
            "parameters": {
                "type": "object",
                "properties": {"hours": {"type": "integer", "default": 6}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_screener_signals",
            "description": "Active BUY or SELL signals across universe for given timeframe.",
            "parameters": {
                "type": "object",
                "properties": {
                    "timeframe": {"type": "string", "default": "day"},
                    "signal": {
                        "type": "string",
                        "enum": ["BUY", "SELL"],
                        "default": "BUY",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_fii_dii_latest",
            "description": "Latest FII/DII institutional flows with bull/bear signal.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_sector_rotation",
            "description": "Latest sector ranking with top/bottom performers.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_upcoming_events",
            "description": "Upcoming market events (earnings, RBI, budget, expiry) in next N days.",
            "parameters": {
                "type": "object",
                "properties": {"days": {"type": "integer", "default": 7}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_options_signal",
            "description": "Options-derived signal for a symbol (PCR, max pain, IV).",
            "parameters": {
                "type": "object",
                "properties": {"symbol": {"type": "string", "default": "NIFTY"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_paper_portfolio",
            "description": "Portfolio snapshot: positions, cash, unrealized P&L.",
            "parameters": {
                "type": "object",
                "properties": {
                    "portfolio": {
                        "type": "string",
                        "enum": ["manual", "agent"],
                        "default": "manual",
                    }
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_paper_performance",
            "description": "Performance metrics: win rate, Sharpe, drawdown, return.",
            "parameters": {
                "type": "object",
                "properties": {"portfolio": {"type": "string", "default": "manual"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_agent_status",
            "description": "Agent enabled/mode/kill switch state.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_agent_decisions",
            "description": "Recent agent decisions log (executed/blocked/skipped).",
            "parameters": {
                "type": "object",
                "properties": {"limit": {"type": "integer", "default": 10}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_tax_summary",
            "description": "Current financial year Indian tax breakdown (STCG/LTCG/intraday).",
            "parameters": {
                "type": "object",
                "properties": {"portfolio": {"type": "string", "default": "manual"}},
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "place_paper_order",
            "description": "DESTRUCTIVE. Place a paper trade order. Requires user confirmation before calling.",
            "parameters": {
                "type": "object",
                "properties": {
                    "portfolio": {
                        "type": "string",
                        "enum": ["manual", "agent"],
                        "default": "manual",
                    },
                    "symbol": {"type": "string"},
                    "side": {"type": "string", "enum": ["BUY", "SELL"]},
                    "quantity": {"type": "integer"},
                    "stop_loss": {"type": "number"},
                    "target_price": {"type": "number"},
                },
                "required": ["symbol", "side", "quantity"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "close_paper_position",
            "description": "DESTRUCTIVE. Close an open paper position.",
            "parameters": {
                "type": "object",
                "properties": {
                    "portfolio": {"type": "string", "default": "manual"},
                    "symbol": {"type": "string"},
                },
                "required": ["symbol"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "activate_kill_switch",
            "description": "DESTRUCTIVE. Halt agent immediately.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "reset_kill_switch",
            "description": "Resume agent after kill switch.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_agent_once",
            "description": "Trigger one agent evaluation cycle.",
            "parameters": {"type": "object", "properties": {}},
        },
    },
]
