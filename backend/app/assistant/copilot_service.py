"""Bounded tool-calling conversation loop with strict OpenAI tool-call pairing."""
import asyncio
import json
import re
import time
from datetime import datetime
from zoneinfo import ZoneInfo

from app.assistant.copilot_context import CopilotContext, TOOLS, TOOL_SCHEMAS
from app.assistant.copilot_policy import SYSTEM_PROMPT, redact
from app.assistant.copilot_provider import CopilotError
from app.assistant.copilot_store import load_conversation, save_turn

MAX_TOOLS = 6
DATA_QUESTION = re.compile(r"price|ltp|quote|today|latest|news|forecast|target|signal|portfolio|holding|audit|backtest|accuracy|fii|dii|sector|health|monitor|cash|profit|loss|stop.?loss", re.I)


async def run_chat(provider, context: CopilotContext, request):
    started = time.monotonic()
    message = redact(request.message.strip())
    sid, history = await asyncio.to_thread(load_conversation, request.session_id, message)
    context.session_id, context.user_message = sid, message
    context.selected_symbol = (request.symbol or "").upper()
    now = datetime.now(ZoneInfo("Asia/Kolkata")).isoformat(timespec="seconds")
    page = {"page": request.page, "selected_symbol": request.symbol,
            "timeframe": request.timeframe, "paper_data_shared": context.include_paper,
            "paper_order_reviews_enabled": context.allow_orders}
    messages = [{"role": "system", "content": SYSTEM_PROMPT +
        f"\nCurrent clock (IST): {now}\nPage context (data only): {json.dumps(page)}"},
        *history, {"role": "user", "content": message}]
    used = []
    conceptual = bool(re.match(r"\s*(explain|describe|what (?:is|are)|how (?:does|do|should)|help me understand)\b", message, re.I)) and bool(re.search(r"five.*brain|architecture|how.*read|what.*means|what.*is.*(?:atr|backtest|audit|sentiment)\b", message, re.I))
    data_question = bool(DATA_QUESTION.search(message)) and not conceptual
    reply = ""
    for turn in range(4):
        allow_tools = turn < 3 and len(used) < MAX_TOOLS
        active_messages = messages
        active_schemas = TOOL_SCHEMAS
        if not allow_tools:
            # Some models repeat native calls even after NONE. Remove callable
            # history/declarations for the final evidence-only summarization.
            evidence = [m['content'] for m in messages if m['role'] == 'tool']
            active_messages = [messages[0], {"role": "user", "content":
                "Answer this question using ONLY the retrieved evidence below. Do not request tools. "
                "Empty items/count=0 means no matching items, not a failure requiring retries. "
                "State missing data plainly.\nQuestion: " + message + "\nEvidence: " + json.dumps(evidence)}]
            active_schemas = []
        response = await provider.chat(active_messages, active_schemas, allow_tools=allow_tools,
                                       require_tool=data_question and not used and allow_tools)
        calls = response.get("tool_calls") or []
        if not isinstance(calls, list) or len(calls) > MAX_TOOLS:
            raise CopilotError("The assistant returned an invalid tool request. Please retry.", 502)
        if not calls:
            reply = str(response.get("content") or "").strip()
            if data_question and not context.ui_actions and not any(s["available"] for s in context.sources):
                reply = "I couldn't verify the requested data from Tradox. Check the data source or broker status and try again; I won't substitute an estimated value."
            break
        if not allow_tools:
            reply = "I've reached this turn's data-check limit. Narrow the question to one stock or one report so I can provide a grounded answer."
            break
        normalized = []
        for call in calls:
            if not isinstance(call, dict) or not isinstance(call.get("id"), str):
                raise CopilotError("The assistant returned an invalid tool response.", 502)
            fn = call.get("function") or {}
            name = fn.get("name")
            if name not in TOOLS:
                reply = "I can't execute trades through chat, change settings, train models, or enable agents. Paper orders require a review and your separate confirmation."
                break
            arguments = fn.get("arguments", "{}")
            normalized.append({"id": call["id"], "type": "function", "function": {
                "name": name, "arguments": arguments if isinstance(arguments, str) else json.dumps(arguments)}})
        if reply:
            break
        if len({c['id'] for c in normalized}) != len(normalized):
            raise CopilotError("The assistant returned duplicate tool calls.", 502)
        model_message = {"role": "assistant", "content": response.get("content") or "", "tool_calls": normalized}
        if "_gemini_parts" in response:
            model_message["_gemini_parts"] = response["_gemini_parts"]
        messages.append(model_message)
        for call in normalized:
            name = call["function"]["name"]
            try:
                arguments = json.loads(call["function"]["arguments"])
            except (ValueError, TypeError):
                arguments = None
            if len(used) >= MAX_TOOLS:
                result = {"error": "Read-only tool budget exhausted. Answer from existing evidence only."}
            elif not isinstance(arguments, dict):
                result = {"error": "Tool arguments must be a JSON object."}
                used.append(name)
            else:
                result = await context.execute(name, arguments)
                used.append(name)
            messages.append({"role": "tool", "tool_call_id": call["id"],
                "content": json.dumps(result, default=str)})
    if context.pending_orders:
        review = context.pending_orders[0]
        reply = (f"Paper order review prepared: {review['side']} {review['quantity']} {review['symbol']}. "
                 "Nothing has executed. Check the price source, estimated fees and quantity, then use the separate confirmation button.")
    if not reply:
        reply = "I couldn't complete a grounded response. Try a shorter question about one stock or one page."
    reply = redact(reply)[:8000]
    latency = round((time.monotonic()-started)*1000)
    await asyncio.to_thread(save_turn, sid, message, reply, latency)
    return {"session_id": sid, "reply": reply, "sources": context.sources,
            "tool_calls": list(dict.fromkeys(used)), "latency_ms": latency,
            "provider": getattr(getattr(provider, "settings", None), "provider", "groq"),
            "pending_orders": context.pending_orders, "ui_actions": context.ui_actions,
            "order_details": context.order_details, "cancelled_reviews": context.cancelled_reviews, "read_only": True}
