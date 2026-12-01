import json
import time
import uuid

from app.assistant.storage import assistant_storage
from app.assistant.tool_registry import ALL_TOOLS
from app.core.logger import setup_logger

logger = setup_logger(__name__)


class ConfirmationManager:
    """
    Stores pending destructive actions. User must approve before execution.
    Auto-expires after 5 minutes.
    """

    TTL_SECONDS = 300

    def __init__(self):
        conn = assistant_storage.get_conn()
        conn.execute("""
            CREATE TABLE IF NOT EXISTS confirmations (
                id TEXT PRIMARY KEY,
                session_id TEXT,
                tool_name TEXT,
                args_json TEXT,
                summary TEXT,
                status TEXT DEFAULT 'pending',   -- pending|approved|rejected|expired|executed
                created_at REAL,
                result_json TEXT
            );
        """)
        conn.commit()
        conn.close()

    def _describe(self, tool_name: str, args: dict) -> str:
        if tool_name == "place_paper_order":
            return (
                f"Place {args.get('side', '?')} {args.get('quantity', '?')} × "
                f"{args.get('symbol', '?')} on {args.get('portfolio', 'manual')} portfolio "
                f"(SL={args.get('stop_loss', '—')}, TGT={args.get('target_price', '—')})"
            )
        if tool_name == "close_paper_position":
            return f"Close {args.get('symbol', '?')} position on {args.get('portfolio', 'manual')} portfolio"
        if tool_name == "activate_kill_switch":
            return "HALT AGENT immediately (kill switch)"
        if tool_name == "reset_kill_switch":
            return "RESUME agent (reset kill switch)"
        if tool_name == "run_agent_once":
            return "Trigger one agent evaluation cycle"
        return f"{tool_name}({args})"

    def create(self, session_id: str, tool_name: str, args: dict) -> dict:
        cid = uuid.uuid4().hex[:12]
        summary = self._describe(tool_name, args)
        conn = assistant_storage.get_conn()
        conn.execute(
            """INSERT INTO confirmations (id, session_id, tool_name, args_json, summary, created_at)
               VALUES (?, ?, ?, ?, ?, ?)""",
            (cid, session_id, tool_name, json.dumps(args or {}), summary, time.time()),
        )
        conn.commit()
        conn.close()
        return {
            "confirmation_id": cid,
            "summary": summary,
            "tool": tool_name,
            "args": args,
        }

    def get(self, cid: str) -> dict | None:
        conn = assistant_storage.get_conn()
        row = conn.execute("SELECT * FROM confirmations WHERE id=?", (cid,)).fetchone()
        conn.close()
        return dict(row) if row else None

    def list_pending(self, session_id: str | None = None) -> list[dict]:

        conn = assistant_storage.get_conn()
        if session_id:
            rows = conn.execute(
                "SELECT * FROM confirmations WHERE session_id=? AND status='pending' ORDER BY created_at DESC",
                (session_id,),
            ).fetchall()
        else:
            rows = conn.execute(
                "SELECT * FROM confirmations WHERE status='pending' ORDER BY created_at DESC LIMIT 20"
            ).fetchall()
        conn.close()
        # expire old ones
        now = time.time()
        out = []
        for r in rows:
            d = dict(r)
            if now - float(d["created_at"]) > self.TTL_SECONDS:
                self._mark(d["id"], "expired")
                continue
            out.append(d)
        return out

    def _mark(self, cid: str, status: str, result: dict | None = None):

        conn = assistant_storage.get_conn()
        conn.execute(
            "UPDATE confirmations SET status=?, result_json=? WHERE id=?",
            (status, json.dumps(result) if result else None, cid),
        )
        conn.commit()
        conn.close()

    def approve(self, cid: str) -> dict:
        row = self.get(cid)
        if not row:
            return {"error": "not found"}
        if row["status"] != "pending":
            return {"error": f"already {row['status']}"}
        if time.time() - float(row["created_at"]) > self.TTL_SECONDS:
            self._mark(cid, "expired")
            return {"error": "expired"}
        tool_name = row["tool_name"]
        args = json.loads(row["args_json"] or "{}")
        if tool_name not in ALL_TOOLS:
            self._mark(cid, "rejected", {"error": "unknown tool"})
            return {"error": "unknown tool"}
        try:
            result = ALL_TOOLS[tool_name](**args)
            self._mark(cid, "executed", result)
            return {"ok": True, "tool": tool_name, "result": result}
        except Exception as e:
            self._mark(cid, "rejected", {"error": str(e)})
            return {"error": str(e)}

    def reject(self, cid: str) -> dict:
        row = self.get(cid)
        if not row:
            return {"error": "not found"}
        if row["status"] != "pending":
            return {"error": f"already {row['status']}"}
        self._mark(cid, "rejected")
        return {"ok": True, "rejected": cid}


confirmation_manager = ConfirmationManager()
