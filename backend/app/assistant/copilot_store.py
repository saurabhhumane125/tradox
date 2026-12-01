"""Reuse the existing assistant DB owner and tables; no schema/pragmas changed."""
import uuid

from app.assistant.copilot_policy import redact
from app.assistant.copilot_provider import CopilotError


def connection():
    from app.assistant.storage import assistant_storage
    return assistant_storage.get_conn()


def load_conversation(session_id: str | None, title: str):
    conn = connection()
    try:
        if not session_id:
            session_id = uuid.uuid4().hex
            conn.execute("INSERT INTO sessions (session_id, title) VALUES (?, ?)",
                         (session_id, "Copilot: " + redact(title)[:64]))
            conn.commit()
            return session_id, []
        exists = conn.execute("SELECT session_id FROM sessions WHERE session_id=?", (session_id,)).fetchone()
        if not exists:
            raise CopilotError("This chat session no longer exists. Start a new chat.", 404)
        rows = conn.execute("SELECT role, content FROM messages WHERE session_id=? AND role IN ('user','assistant') ORDER BY id DESC LIMIT 12", (session_id,)).fetchall()
        history, budget = [], 0
        for row in rows:
            text = redact(str(row["content"]))[:3500]
            if budget + len(text) > 7000:
                break
            history.append({"role": row["role"], "content": text})
            budget += len(text)
        history.reverse()
        if history and history[0]["role"] == "assistant":
            history.pop(0)
        return session_id, history
    finally:
        conn.close()


def save_turn(session_id, message, reply, latency_ms):
    conn = connection()
    try:
        conn.execute("INSERT INTO messages (session_id,role,content) VALUES (?,'user',?)", (session_id, redact(message)))
        conn.execute("INSERT INTO messages (session_id,role,content,latency_ms) VALUES (?,'assistant',?,?)", (session_id, redact(reply), latency_ms))
        conn.execute("UPDATE sessions SET updated_at=datetime('now') WHERE session_id=?", (session_id,))
        conn.commit()
    except BaseException:
        conn.rollback()
        raise
    finally:
        conn.close()
