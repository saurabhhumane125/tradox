"""A fixed read-only data capability boundary; no legacy action tools imported."""
import asyncio
import json
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.assistant.copilot_policy import redact
from app.assistant.copilot_orders import PaperOrderArgs, PaperOrderRequest, OrderReviewError

Timeframe = Literal["day", "1minute", "5minute", "15minute", "30minute"]


class Args(BaseModel):
    model_config = ConfigDict(extra="forbid")


class StockArgs(Args):
    symbol: str = Field(min_length=1, max_length=24, pattern=r"^[A-Za-z0-9&_.-]+$")
    timeframe: Timeframe = "day"


class ForecastArgs(Args):
    symbol: str = Field(min_length=1, max_length=24, pattern=r"^[A-Za-z0-9&_.-]+$")


class NewsArgs(Args):
    symbol: str | None = Field(default=None, max_length=24, pattern=r"^[A-Za-z0-9&_.-]+$")
    hours: int = Field(default=24, ge=1, le=48)


class ScreenerArgs(Args):
    timeframe: Timeframe = "day"
    signal: Literal["BUY", "SELL", "HOLD"] = "BUY"


class WorkspaceArgs(Args):
    page: Literal["overview", "stock", "screener", "news", "audit", "backtest", "paper", "monitoring", "settings"]
    symbol: str | None = Field(default=None, max_length=24)


class GuideArgs(Args):
    topic: Literal["all", "overview", "brains", "charts", "forecasts", "paper", "news", "audit", "backtest", "operations", "voice"] = "all"


TOOLS = {
    "get_project_guide": (GuideArgs, "Read the complete structured Tradox project guide: pages, five brains, charts/forecast interpretation, manual order rules, news, audit, backtests, architecture and live voice. Use for project/how-to questions, not as proof of current market data."),
    "prepare_paper_order": (PaperOrderRequest, "Prepare a MARKET paper BUY/SELL review INSIDE Copilot. Call even with missing quantity/symbol to stage the user's intent and ask for missing details. Accept spoken quantities (ten shares) and follow-up answers. Never navigate to a trading drawer or execute. The separate Confirm BUY/SELL button is inside Copilot."),
    "open_workspace": (WorkspaceArgs, "Open a project page or a stock chart on the user's explicit navigation command. Does not run backtests, inference or orders."),
    "cancel_paper_review": (Args, "Cancel unexecuted paper order reviews in THIS Copilot session when the user says cancel/discard the review. Does not affect filled orders or holdings."),
    "get_universe": (Args, "Get the configured stock universe; resolve company names to supported symbols."),
    "get_stock_snapshot": (StockArgs, "Get an existing stored prediction, quote/session metadata and indicators. Does not generate a new prediction."),
    "get_swing_forecasts": (ForecastArgs, "Read swing research forecasts with audit logging explicitly disabled."),
    "get_news": (NewsArgs, "Read recent news, sources, sentiment and verification. Optional symbol must be in the universe."),
    "get_screener": (ScreenerArgs, "Read stored screener candidates, never run bulk inference."),
    "get_market_context": (Args, "Read dated FII/DII flows, sector observations and upcoming events."),
    "get_paper_snapshot": (Args, "Read manual portfolio, orders and closed trades ONLY if Include paper data is enabled."),
    "get_forecast_audit": (Args, "Read resolved accuracy samples and pending/realized forecast rows; never resolve or export anything."),
    "get_backtest_report": (StockArgs, "Read the latest EXISTING saved backtest report; never run a simulation."),
    "get_system_status": (Args, "Read API/broker status and previously collected model/data/system monitoring; never run scans."),
}
TOOL_SCHEMAS = [{"type": "function", "function": {"name": name,
    "description": description, "parameters": model.model_json_schema()}}
    for name, (model, description) in TOOLS.items()]


def compact(value, depth=0):
    if depth > 7:
        return "[nested data omitted]"
    if isinstance(value, dict):
        return {str(k): compact(v, depth+1) for k, v in list(value.items())[:60]
                if not any(s in str(k).lower() for s in ("api_key", "token", "secret", "password", "authorization"))}
    if isinstance(value, list):
        return [compact(v, depth+1) for v in value[:12]]
    if isinstance(value, str):
        return redact(value[:1400])
    return value


class CopilotContext:
    def __init__(self, client: httpx.AsyncClient, include_paper=False, orders=None, allow_orders=False):
        self.client = client
        self.include_paper = include_paper
        self.orders, self.allow_orders = orders, allow_orders
        self.session_id = None
        self.user_message = ""
        self.selected_symbol = None
        self.pending_orders = []
        self.ui_actions = []
        self.order_details = None
        self.cancelled_reviews = []
        self.sources: list[dict] = []
        self._universe: dict | None = None
        self._symbols: set[str] = set()
        self._cache: dict[str, dict] = {}

    def evidence(self, label, path, data, *, available=True, href=None):
        ident = len(self.sources) + 1
        source = {"id": ident, "label": label, "endpoint": path,
                  "fetched_at": datetime.now(timezone.utc).isoformat(),
                  "available": available, "href": href}
        self.sources.append(source)
        data = compact(data)
        if len(json.dumps(data, default=str)) > 9000:
            data = {"truncated": True, "excerpt": json.dumps(data, default=str)[:8500]}
        return {"source_id": ident, **source, "data": data}

    async def read(self, path: str, label: str, href=None):
        # Paths are constructed ONLY below from validated typed arguments.
        if path in self._cache:
            return self._cache[path]
        try:
            response = await asyncio.wait_for(self.client.get(path), timeout=20)
            data = response.json() if response.is_success else {"error": f"Data unavailable (HTTP {response.status_code})."}
            available = response.is_success and not (isinstance(data, dict) and data.get("error"))
        except (httpx.HTTPError, ValueError, asyncio.TimeoutError):
            data, available = {"error": "This data source did not respond."}, False
        item = self.evidence(label, path, data, available=bool(available), href=href)
        self._cache[path] = item
        return item

    async def universe(self):
        if self._universe is None:
            try:
                response = await self.client.get("/stocks/universe")
                response.raise_for_status()
                stocks = response.json().get("stocks", [])[:120]
                self._symbols = {str(s.get("symbol", "")).upper() for s in stocks}
                catalog = {str(s.get("symbol", "")): str(s.get("name", ""))[:80] for s in stocks}
                self._universe = self.evidence("Stock universe", "/stocks/universe",
                    {"total": len(stocks), "companies": catalog}, href="/screener")
                # This bounded name catalog is needed in full to resolve all symbols.
                self._universe["data"] = {"total": len(stocks), "companies": catalog}
            except (httpx.HTTPError, ValueError, TypeError):
                self._universe = self.evidence("Stock universe", "/stocks/universe",
                    {"error": "Stock universe is unavailable."}, available=False, href="/screener")
        return self._universe

    async def symbol(self, value):
        universe = await self.universe()
        symbol = value.strip().upper()
        if symbol not in self._symbols:
            raise ValueError("Symbol is unavailable or outside the configured universe. Resolve it with get_universe.")
        return symbol

    async def execute(self, name: str, arguments: dict):
        if name not in TOOLS:
            return {"error": "Not permitted. Only the listed read-only research tools are available."}
        try:
            args = TOOLS[name][0].model_validate(arguments)
            return await self._execute(name, args)
        except OrderReviewError as exc:
            return {"error": str(exc)}
        except (ValidationError, ValueError):
            return {"error": "Invalid tool arguments or unsupported symbol. Use the documented fields and configured universe."}
        except Exception:
            # Do not return exception text, paths, provider payloads or credentials.
            return {"error": "The requested data is unavailable. Do not infer numerical values."}

    async def _execute(self, name, args):
        if name == "get_project_guide":
            from app.assistant.copilot_knowledge import project_guide
            return self.evidence("Tradox project guide", "project-guide", project_guide(args.topic))
        if name == "cancel_paper_review":
            if not self.orders or not re.search(r"\b(cancel|discard)\b", self.user_message, re.I):
                return {"error": "Cancelling a review requires an explicit user request."}
            self.cancelled_reviews = await self.orders.cancel_pending(self.session_id)
            return {"cancelled_reviews": self.cancelled_reviews, "note": "Unexecuted Copilot reviews only. Holdings and completed trades are unchanged."}
        if name == "open_workspace":
            if not re.search(r"\b(open|show|go to|take me|switch|navigate)\b", self.user_message, re.I):
                return {"error": "Navigation requires an explicit user request."}
            paths = {"overview": "/", "screener": "/screener", "news": "/news", "audit": "/audit", "backtest": "/backtest", "paper": "/paper-trading", "monitoring": "/monitoring", "settings": "/settings"}
            symbol = await self.symbol(args.symbol or self.selected_symbol or "") if args.page == "stock" else None
            path = f"/stock/{symbol}" if symbol else paths[args.page]
            self.ui_actions.append({"type": "navigate", "path": path, "symbol": symbol})
            return {"opened": path, "selected_symbol": symbol, "note": "Navigation only. No trades, inference or backtests executed."}
        if name == "prepare_paper_order":
            if not self.allow_orders or self.orders is None:
                return {"error": "Enable Allow paper orders first. A separate confirmation is always required."}
            self.pending_orders = await self.orders.active_reviews(self.session_id, [r["id"] for r in self.pending_orders])
            if self.pending_orders:
                return {"error": "One review per message. Confirm or cancel it before requesting another."}
            universe = await self.universe()
            intent = await self.orders.resolve_intent(self.session_id, self.user_message,
                self.selected_symbol, universe.get("data", {}).get("companies", {}))
            if not intent:
                return {"error": "Ask for one explicit paper BUY or SELL. Do not infer an order from research, quotes, recommendations or model arguments."}
            for key, value in args.model_dump(exclude_none=True).items():
                if key in intent and intent[key] != value:
                    return {"error": "Tool arguments do not match the user's order details. Use the verified user intent.", "user_intent": intent}
            missing = [key for key in ("side", "symbol", "quantity") if not intent.get(key)]
            if missing:
                self.order_details = {**intent, "missing": missing}
                return {"needs_details": missing, "user_intent": intent,
                        "instruction": "Ask for the missing details here in Copilot. Call prepare_paper_order again on the follow-up. Do not send the user to the paper desk."}
            review = await self.orders.prepare(self.session_id, PaperOrderArgs.model_validate(intent))
            self.pending_orders.append(review)
            summary = {k: v for k, v in review.items() if k != "id"}
            return self.evidence("Paper order review (NOT executed)", "paper-order-review", summary, href="/paper-trading")
        if name == "get_universe":
            return await self.universe()
        if name == "get_stock_snapshot":
            symbol = await self.symbol(args.symbol)
            from app.prediction_engine.prediction_store import prediction_store
            prediction = await asyncio.to_thread(prediction_store.get_latest, symbol, args.timeframe)
            stored = self.evidence("Stored prediction", f"/prediction/{symbol}/history?timeframe={args.timeframe}&limit=1",
                {"symbol": symbol, "timeframe": args.timeframe, "prediction": prediction,
                 "note": "Existing prediction; no new inference. Quote and model prices are separate."},
                available=bool(prediction), href=f"/stock/{symbol}")
            session = await self.read(f"/market/session/{symbol}?timeframe={args.timeframe}", "Broker session / quote", f"/stock/{symbol}")
            indicators = await self.read(f"/stocks/{symbol}/indicators?timeframe={args.timeframe}", "Stored indicators", f"/stock/{symbol}")
            # Candles are bounded in returned context but session timestamps remain.
            return {"stored_model": stored, "session": session, "indicators": indicators}
        if name == "get_swing_forecasts":
            symbol = await self.symbol(args.symbol)
            return await self.read(f"/swing/forecast/{symbol}?log_audit=false", "Swing research forecasts", f"/stock/{symbol}")
        if name == "get_news":
            path = f"/stocks/{await self.symbol(args.symbol)}/news?hours={args.hours}" if args.symbol else f"/news/recent?hours={args.hours}"
            return await self.read(path, "News / sentiment", "/news")
        if name == "get_screener":
            return await self.read(f"/prediction/screener/signals?timeframe={args.timeframe}&signal={args.signal}", "Stored screener signals", "/screener")
        if name == "get_market_context":
            return {"flows": await self.read("/fii-dii/latest", "FII/DII cash flow", "/"),
                    "sectors": await self.read("/sector/latest", "Sector observations", "/"),
                    "events": await self.read("/events/upcoming?days=7", "Upcoming events", "/")}
        if name == "get_paper_snapshot":
            if not self.include_paper:
                return {"error": "Paper data was not shared. Ask the user to enable Include paper data; do not bypass this."}
            return {"portfolio": await self.read("/paper/portfolio/manual", "Manual paper portfolio", "/paper-trading"),
                    "orders": await self.read("/paper/orders/manual?limit=10", "Manual paper order blotter", "/paper-trading"),
                    "closed_trades": await self.read("/paper/history/manual?limit=10", "Manual closed trades", "/paper-trading")}
        if name == "get_forecast_audit":
            return {"summary": await self.read("/swing/audit/summary", "Resolved forecast metrics", "/audit"),
                    "forecasts": await self.read("/swing/audit/pivoted?limit=10", "Logged targets / realized outcomes", "/audit")}
        if name == "get_system_status":
            return {"api": await self.read("/health", "API / broker authentication", "/monitoring"),
                    "health": await self.read("/monitoring/health/latest?limit=1", "Recorded system health", "/monitoring"),
                    "models": await self.read("/monitoring/model/monitor/state", "Recorded model monitor", "/monitoring"),
                    "quality": await self.read("/monitoring/data-quality/events?limit=6", "Data-quality events", "/monitoring")}
        if name == "get_backtest_report":
            symbol = await self.symbol(args.symbol)
            result = await asyncio.to_thread(read_backtest, symbol, args.timeframe)
            return self.evidence("Existing backtest report", "saved-backtest-report", result,
                available="error" not in result, href="/backtest")
        return {"error": "Unsupported read-only operation."}


def read_backtest(symbol: str, timeframe: str) -> dict:
    from app.core.config import load_yaml_config
    directory = Path(load_yaml_config("backtest_config.yaml")["reporting"]["output_dir"])
    files = sorted(directory.glob(f"backtest_{symbol}_{timeframe}_*.json"), reverse=True)
    if not files:
        return {"error": "No saved report exists. Run a backtest manually in Backtest laboratory."}
    path = files[0]
    if path.stat().st_size > 2_000_000:
        return {"error": "The saved report is too large for assistant context."}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {"request": data.get("request"), "generated_at": data.get("generated_at"),
            "result": data.get("result"), "note": "Historical simulation; no new backtest was run."}
