# backend/app/assistant/rag_indexer.py

import asyncio
import threading
from typing import Any, Optional

from app.assistant.rag_store import rag_store
from app.core.logger import setup_logger
from app.core.inference_executor import indexing_work

logger = setup_logger(__name__)


class RagIndexer:
    """Periodically indexes news, decisions, trades, predictions into ChromaDB."""

    def __init__(self):
        self._task: Optional[asyncio.Task] = None
        self._running = False
        self._stop_requested = threading.Event()

    def _index_news(self, hours: int = 24) -> int:
        try:
            from app.news_engine.news_db import news_db

            fetch_func = getattr(
                news_db,
                "get_recent",
                getattr(news_db, "get_recent_news", getattr(news_db, "get_news", None)),
            )
            items: list[dict[str, Any]] = fetch_func(hours=hours) if fetch_func else []

            for i in items:
                if self._stop_requested.is_set():
                    break
                doc_id = f"news_{i.get('id')}"
                text = f"{i.get('title', '')} — {i.get('summary', '')} [{i.get('source', '')}]"
                meta = {
                    "symbol": i.get("symbol", ""),
                    "source": i.get("source", ""),
                    "sentiment": float(i.get("sentiment_score") or 0.0),
                    "created_at": str(i.get("created_at", "")),
                }
                rag_store.upsert("news", doc_id, text, meta)
            return len(items)
        except Exception as e:
            logger.debug(f"index_news err: {e}")
            return 0

    def _index_decisions(self, limit: int = 100) -> int:
        try:
            from app.agent.decision_logger import decision_logger

            rows = decision_logger.get_recent(limit=limit)
            for r in rows:
                if self._stop_requested.is_set():
                    break
                doc_id = f"dec_{r.get('id')}"
                text = (
                    f"{r.get('action')} {r.get('symbol')} {r.get('timeframe')} "
                    f"strategy={r.get('strategy')} score={r.get('score')} "
                    f"reason={r.get('reason')}"
                )
                meta = {
                    "symbol": r.get("symbol", ""),
                    "action": r.get("action", ""),
                    "created_at": str(r.get("created_at", "")),
                }
                rag_store.upsert("decisions", doc_id, text, meta)
            return len(rows)
        except Exception as e:
            logger.debug(f"index_decisions err: {e}")
            return 0

    def _index_trades(self, limit: int = 200) -> int:
        try:
            from app.paper_engine.performance_tracker import performance_tracker

            n = 0
            for pf in ("manual", "agent"):
                for t in performance_tracker.get_trades(pf, limit=limit):
                    if self._stop_requested.is_set():
                        break
                    doc_id = f"trade_{pf}_{t.get('trade_id')}"
                    text = (
                        f"{pf} {t.get('side')} {t.get('symbol')} qty={t.get('qty')} "
                        f"entry={t.get('entry_price')} exit={t.get('exit_price')} "
                        f"pnl={t.get('net_pnl')} reason={t.get('reason')}"
                    )
                    meta = {
                        "portfolio": pf,
                        "symbol": t.get("symbol", ""),
                        "pnl": float(t.get("net_pnl") or 0.0),
                        "exit_time": str(t.get("exit_time", "")),
                    }
                    rag_store.upsert("trades", doc_id, text, meta)
                    n += 1
            return n
        except Exception as e:
            logger.debug(f"index_trades err: {e}")
            return 0

    def run_once(self) -> dict:
        return {
            "news": self._index_news(hours=48),
            "decisions": self._index_decisions(limit=200),
            "trades": self._index_trades(limit=200),
            "counts": rag_store.count(),
        }

    async def _loop(self):
        while self._running:
            try:
                # Embeddings perform synchronous local HTTP calls and can take
                # minutes for an index batch. Keep them off the API event loop.
                await indexing_work.run(self.run_once)
            except Exception as e:
                logger.error(f"rag_indexer loop err: {e}")
            await asyncio.sleep(600)

    def start(self):
        if self._running:
            return
        self._running = True
        self._stop_requested.clear()
        self._task = asyncio.create_task(self._loop())
        logger.info("RAG indexer started")

    def stop(self):
        self._running = False
        self._stop_requested.set()
        if self._task:
            self._task.cancel()


rag_indexer = RagIndexer()
