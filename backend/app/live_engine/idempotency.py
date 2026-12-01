import hashlib
import time

from app.live_engine.config import get_live_config
from app.live_engine.storage import live_storage


class IdempotencyManager:
    """Prevents duplicate live orders across retries."""

    def __init__(self):
        self.cfg = get_live_config()

    def make_key(
        self,
        ledger: str,
        symbol: str,
        side: str,
        qty: int,
        order_type: str,
        price: float | None,
    ) -> str:
        window = int(time.time() // self.cfg.idempotency_ttl())
        raw = f"{ledger}|{symbol}|{side}|{qty}|{order_type}|{price or 0}|{window}"
        return hashlib.sha256(raw.encode()).hexdigest()[:24]

    def already_placed(self, key: str) -> dict | None:
        conn = live_storage.get_conn()
        row = conn.execute(
            "SELECT * FROM live_orders WHERE idempotency_key=?",
            (key,),
        ).fetchone()
        conn.close()
        return dict(row) if row else None


idempotency_mgr = IdempotencyManager()
