# backend/app/assistant/orchestrator.py

import json
import time
import uuid
from typing import Any, Optional

from app.assistant.cloud_client import groq_client
from app.assistant.ollama_client import ollama_client
from app.assistant.rag_store import rag_store
from app.assistant.storage import assistant_storage
from app.assistant.tool_registry import ALL_TOOLS, DESTRUCTIVE_TOOLS, TOOL_SCHEMAS
from app.core.config import load_yaml_config
from app.core.logger import setup_logger

logger = setup_logger(__name__)


SYSTEM_PROMPT = """You are Tradox Copilot — AI trading assistant for Indian stock markets.

You have live access to Upstox market data, model predictions, news, FII/DII flows, options data, sector rotation, events, and paper trading via TOOLS. Use tools for ALL data — never guess.

RULES:
1. Use tools first. Only speak from tool results.
2. Be concise: 2-4 sentences unless user asks for detail.
3. Money format: use ₹ symbol. Report crores as "₹XXX cr" (NOT billions).
4. Percentages: 1 decimal (e.g. "45.2%").
5. Destructive actions (place_paper_order, close_paper_position, activate_kill_switch): describe intent, ask "type CONFIRM to proceed" — never call directly.
6. If tool returns error/no data → say so, suggest next step.
7. Cite freshness ("as of latest snapshot", "today").
8. Indian trading domain expert: understand STCG (20%), LTCG (12.5% >1L), PCR, OI, ATR, ADX, Kelly, regime.
9. If user pastes news → verify via get_stock_news / get_recent_news.
10. RAG_CONTEXT (if provided) = semantic search results from user's history — use as background.
"""


class AssistantOrchestrator:
    def __init__(self):
        cfg = load_yaml_config("assistant_config.yaml")
        self.a = cfg["assistant"]
        self.s = cfg["safety"]
        self.m = cfg["memory"]
        self.r = cfg["cloud_router"]
        self.max_turns = int(self.m["max_turns_in_context"])
        self.max_tools = int(self.s["max_tools_per_turn"])
        self.read_only = bool(self.s["read_only_default"])
        self.route_over_len = int(self.r["route_if_message_length_over"])
        self.route_over_tools = int(self.r["route_if_tools_expected_over"])

    # ── sessions ──
    def new_session(self, title: str = "") -> str:
        sid = uuid.uuid4().hex[:16]
        conn = assistant_storage.get_conn()
        conn.execute(
            "INSERT INTO sessions (session_id, title) VALUES (?, ?)",
            (sid, title or "New chat"),
        )
        conn.commit()
        conn.close()
        return sid

    def _load_history(self, session_id: str) -> list[dict[str, Any]]:
        """
        Reconstruct clean chat history for Ollama.
        Skips tool_calls / tool messages from previous turns to avoid
        schema mismatches (Ollama re-validates function-call structure).
        Only keeps user + assistant text.
        """
        conn = assistant_storage.get_conn()
        rows = conn.execute(
            """SELECT role, content FROM messages
               WHERE session_id=? AND role IN ('user','assistant')
               AND content IS NOT NULL AND content != ''
               ORDER BY id DESC LIMIT ?""",
            (session_id, self.max_turns * 2),
        ).fetchall()
        conn.close()
        rows = list(reversed(rows))
        return [{"role": str(r["role"]), "content": str(r["content"])} for r in rows]

    def _save_msg(
        self,
        session_id: str,
        role: str,
        content: str,
        tool_calls: Optional[list] = None,
        tool_name: Optional[str] = None,
        latency_ms: Optional[int] = None,
    ):
        conn = assistant_storage.get_conn()
        conn.execute(
            """INSERT INTO messages (session_id, role, content, tool_calls_json, tool_name, latency_ms)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (
                session_id,
                role,
                content,
                json.dumps(tool_calls) if tool_calls else None,
                tool_name,
                latency_ms,
            ),
        )
        conn.execute(
            "UPDATE sessions SET updated_at=datetime('now') WHERE session_id=?",
            (session_id,),
        )
        conn.commit()
        conn.close()

    # ── tools ──
    def _exec_tool(self, session_id: str, name: str, args: dict) -> dict:
        if name not in ALL_TOOLS:
            return {"error": f"unknown tool: {name}"}

        # Destructive → create confirmation, return summary instead of executing
        if name in DESTRUCTIVE_TOOLS:
            from app.assistant.confirmations import confirmation_manager

            if self.read_only:
                return {
                    "pending_confirmation": True,
                    "read_only_mode": True,
                    "message": f"Read-only mode: I would {name}({args}) but trading is disabled in config.",
                }
            conf = confirmation_manager.create(session_id, name, args or {})
            return {
                "pending_confirmation": True,
                "confirmation_id": conf["confirmation_id"],
                "summary": conf["summary"],
                "message": "Awaiting user confirmation. Show this to user with Approve/Reject buttons.",
            }

        # Read-only tools execute immediately
        try:
            result = ALL_TOOLS[name](**(args or {}))
            conn = assistant_storage.get_conn()
            conn.execute(
                "INSERT INTO tool_calls (session_id, tool_name, args_json, result_json, ok) VALUES (?, ?, ?, ?, 1)",
                (
                    session_id,
                    name,
                    json.dumps(args or {}),
                    json.dumps(result, default=str)[:8000],
                ),
            )
            conn.commit()
            conn.close()
            return result
        except Exception as e:
            logger.error(f"tool {name} error: {e}")
            return {"error": str(e)}

    # ── router ──
    def _should_use_cloud(self, message: str) -> bool:
        if not groq_client.available():
            return False
        if len(message) > self.route_over_len:
            return True
        return False

    # ── RAG augmentation ──
    def _rag_context(self, query: str) -> str:
        try:
            hits = rag_store.search(query, k=3)
            if not hits:
                return ""
            snippets = []
            for h in hits:
                snippets.append(
                    f"[{h['collection']}] {h['doc'][:250]} (sim={h['similarity']})"
                )
            return "RAG_CONTEXT:\n" + "\n".join(snippets)
        except Exception:
            return ""

    # ── main chat ──
    def chat(
        self, session_id: str | None, user_message: str, model: str | None = None
    ) -> dict[str, Any]:
        if not session_id:
            session_id = self.new_session()
        t0 = time.time()
        self._save_msg(session_id, "user", user_message)

        history = self._load_history(session_id)
        rag_ctx = self._rag_context(user_message)
        from app.assistant.personalization import personalization

        sys_prompt = SYSTEM_PROMPT
        prefs_ctx = personalization.context_summary()
        if prefs_ctx:
            sys_prompt += f"\n\nUSER PREFERENCES (respect these):\n{prefs_ctx}"
        if rag_ctx:
            sys_prompt += f"\n\n{rag_ctx}"

        messages: list[dict[str, Any]] = [{"role": "system", "content": sys_prompt}]
        messages.extend(history)
        use_cloud = self._should_use_cloud(user_message)

        tool_calls_made: list[dict[str, Any]] = []
        final_text = ""

        for _ in range(self.max_tools + 1):
            resp: Any = None
            if use_cloud:
                resp = groq_client.chat(messages=messages, tools=TOOL_SCHEMAS)
                if (
                    isinstance(resp, dict)
                    and "error" in resp
                    and self.r.get("fallback_on_local_error", True)
                ):
                    logger.warning(
                        f"cloud failed, falling back to local: {resp.get('error')}"
                    )
                    resp = ollama_client.chat(
                        messages=messages, model=model, tools=TOOL_SCHEMAS, stream=False
                    )
            else:
                resp = ollama_client.chat(
                    messages=messages, model=model, tools=TOOL_SCHEMAS, stream=False
                )

            # Robust response parsing (handles dict or Ollama ChatResponse object)
            content = ""
            tcalls: list[Any] = []

            if isinstance(resp, dict):
                msg_val = resp.get("message")
                if isinstance(msg_val, dict):
                    content = str(msg_val.get("content") or "")
                    tcalls = list(msg_val.get("tool_calls") or [])
                elif msg_val is not None:
                    content = str(getattr(msg_val, "content", "") or "")
                    tcalls = list(getattr(msg_val, "tool_calls", []) or [])
            elif resp is not None:
                msg_val = getattr(resp, "message", None)
                if msg_val is not None:
                    content = str(getattr(msg_val, "content", "") or "")
                    tcalls = list(getattr(msg_val, "tool_calls", []) or [])
                else:
                    content = str(resp)

            if tcalls:
                messages.append(
                    {"role": "assistant", "content": content, "tool_calls": tcalls}
                )
                for tc in tcalls:
                    fn = (
                        tc.get("function")
                        if isinstance(tc, dict)
                        else getattr(tc, "function", {})
                    )
                    fn_dict = (
                        fn if isinstance(fn, dict) else getattr(fn, "__dict__", {})
                    )
                    name = (
                        fn_dict.get("name", "")
                        if isinstance(fn_dict, dict)
                        else getattr(fn, "name", "")
                    )
                    args = (
                        fn_dict.get("arguments", {})
                        if isinstance(fn_dict, dict)
                        else getattr(fn, "arguments", {})
                    )

                    if isinstance(args, str):
                        try:
                            args = json.loads(args)
                        except Exception:
                            args = {}

                    result = self._exec_tool(
                        session_id, str(name), args if isinstance(args, dict) else {}
                    )
                    tool_calls_made.append(
                        {
                            "name": name,
                            "args": args,
                            "result_summary": str(result)[:200],
                        }
                    )
                    messages.append(
                        {
                            "role": "tool",
                            "name": name,
                            "content": json.dumps(result, default=str)[:6000],
                        }
                    )
                continue

            final_text = content
            break

        latency_ms = int((time.time() - t0) * 1000)
        self._save_msg(
            session_id,
            "assistant",
            final_text,
            tool_calls=tool_calls_made if tool_calls_made else None,
            latency_ms=latency_ms,
        )

        from app.assistant.confirmations import confirmation_manager

        pending = confirmation_manager.list_pending(session_id)

        return {
            "session_id": session_id,
            "reply": final_text,
            "tool_calls": tool_calls_made,
            "latency_ms": latency_ms,
            "routed_to": "cloud" if use_cloud else "local",
            "pending_confirmations": pending,
        }


assistant_orchestrator = AssistantOrchestrator()
