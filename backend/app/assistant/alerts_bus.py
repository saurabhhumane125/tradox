# backend/app/assistant/alerts_bus.py

import asyncio
import json
from typing import Any, Optional

from app.assistant.storage import assistant_storage
from app.core.config import load_yaml_config
from app.core.logger import setup_logger

logger = setup_logger(__name__)


class AlertsBus:
    """
    Watches monitoring alerts + agent decisions + FII/DII + kill switch,
    generates assistant-facing notifications for the floating widget.
    """

    def __init__(self):
        cfg = load_yaml_config("assistant_config.yaml")["alerts"]
        self.enabled = bool(cfg["enabled"])
        self.interval = int(cfg["poll_interval_seconds"])
        self.keep_days = int(cfg["keep_days"])
        self.notify_on = set(cfg["notify_on"])
        self.fii_extreme = float(cfg["fii_extreme_threshold_cr"])
        self.news_impact_min = float(cfg["news_impact_min"])
        self._task: Optional[asyncio.Task] = None
        self._running = False
        self._init_table()
        self._seen_ids: dict[str, set[Any]] = {
            "alerts": set(),
            "decisions": set(),
            "news": set(),
        }
        self._last_kill_state = False

    def _init_table(self):
        conn = assistant_storage.get_conn()
        conn.execute("""
            CREATE TABLE IF NOT EXISTS assistant_alerts (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                created_at TEXT DEFAULT (datetime('now')),
                kind TEXT NOT NULL,
                severity TEXT NOT NULL,      -- info | warning | critical
                title TEXT NOT NULL,
                message TEXT,
                meta_json TEXT,
                dismissed INTEGER DEFAULT 0
            );
        """)
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_a_alerts_created ON assistant_alerts(created_at DESC)"
        )
        conn.commit()
        conn.close()

    def _emit(
        self,
        kind: str,
        severity: str,
        title: str,
        message: str,
        meta: Optional[dict] = None,
    ):
        conn = assistant_storage.get_conn()
        conn.execute(
            """INSERT INTO assistant_alerts (kind, severity, title, message, meta_json)
               VALUES (?, ?, ?, ?, ?)""",
            (kind, severity, title, message, json.dumps(meta or {})),
        )
        conn.commit()
        conn.close()
        logger.info(f"[assistant-alert:{severity}] {title}")

    def _check_monitoring_alerts(self):
        try:
            from app.monitoring.alert_manager import alert_manager

            # Fallback safe descriptor access
            recent_func = getattr(
                alert_manager, "get_recent", getattr(alert_manager, "recent", None)
            )
            if recent_func:
                recent = recent_func(limit=20)
                for a in recent:
                    if a["id"] in self._seen_ids["alerts"]:
                        continue
                    self._seen_ids["alerts"].add(a["id"])
                    cat = a.get("category", "")
                    title = a.get("title", "")
                    if "drift" in cat and "drift_confirmed" in self.notify_on:
                        self._emit(
                            "drift",
                            "critical",
                            title,
                            a.get("message", ""),
                            {"category": cat},
                        )
        except Exception as e:
            logger.debug(f"check_monitoring err: {e}")

    def _check_agent_decisions(self):
        if "agent_executed_trade" not in self.notify_on:
            return
        try:
            from app.agent.decision_logger import decision_logger

            recent = decision_logger.get_recent(limit=10)
            for d in recent:
                if d["id"] in self._seen_ids["decisions"]:
                    continue
                self._seen_ids["decisions"].add(d["id"])
                if d.get("action") == "EXECUTED":
                    self._emit(
                        "agent_trade",
                        "info",
                        f"Agent executed {d.get('symbol')}",
                        f"{d.get('strategy')} · score {d.get('score')} · {d.get('reason', '')[:100]}",
                        {"symbol": d.get("symbol"), "action": d.get("action")},
                    )
        except Exception as e:
            logger.debug(f"check_decisions err: {e}")

    def _check_kill_switch(self):
        if "kill_switch_activated" not in self.notify_on:
            return
        try:
            from app.agent.kill_switch import kill_switch

            active = kill_switch.is_active()
            if active and not self._last_kill_state:
                self._emit(
                    "kill_switch",
                    "critical",
                    "Agent halted",
                    "Kill switch activated — agent halted immediately",
                    {"active": True},
                )
            self._last_kill_state = active
        except Exception as e:
            logger.debug(f"check_kill err: {e}")

    def _check_fii_dii(self):
        if "fii_dii_extreme" not in self.notify_on:
            return
        try:
            from app.data_engine.storage.fii_dii_store import fii_dii_store

            latest = fii_dii_store.get_latest()
            if not latest:
                return
            marker = latest.get("date")
            if marker in self._seen_ids["news"]:
                return
            fii = float(latest.get("fii_cash_net") or 0)
            if abs(fii) >= self.fii_extreme:
                self._seen_ids["news"].add(marker)
                sig = "buying" if fii > 0 else "selling"
                self._emit(
                    "fii_extreme",
                    "warning",
                    f"FII extreme {sig}",
                    f"FII net ₹{fii:.0f} cr on {marker} — expect {'bullish' if fii > 0 else 'bearish'} bias",
                    {"date": marker, "fii_net_cr": fii},
                )
        except Exception as e:
            logger.debug(f"check_fii err: {e}")

    def _prune_old(self):
        try:
            conn = assistant_storage.get_conn()
            conn.execute(
                "DELETE FROM assistant_alerts WHERE created_at < datetime('now', ?)",
                (f"-{self.keep_days} days",),
            )
            conn.commit()
            conn.close()
        except Exception:
            pass

    async def _loop(self):
        # bootstrap: mark all existing as seen (don't spam on startup)
        try:
            from app.agent.decision_logger import decision_logger

            self._seen_ids["decisions"].update(
                {d["id"] for d in decision_logger.get_recent(limit=50)}
            )

            from app.monitoring.alert_manager import alert_manager

            recent_alerts_func = getattr(
                alert_manager, "get_recent", getattr(alert_manager, "recent", None)
            )
            if recent_alerts_func:
                self._seen_ids["alerts"].update(
                    {a["id"] for a in recent_alerts_func(limit=50)}
                )
        except Exception:
            pass

        prune_counter = 0
        while self._running:
            try:
                self._check_monitoring_alerts()
                self._check_agent_decisions()
                self._check_kill_switch()
                self._check_fii_dii()
                prune_counter += 1
                if prune_counter >= 60:
                    self._prune_old()
                    prune_counter = 0
            except Exception as e:
                logger.error(f"alerts loop err: {e}")
            await asyncio.sleep(self.interval)

    def list_recent(self, limit: int = 30, only_undismissed: bool = True) -> list[dict]:
        conn = assistant_storage.get_conn()
        q = "SELECT * FROM assistant_alerts"
        if only_undismissed:
            q += " WHERE dismissed=0"
        q += " ORDER BY id DESC LIMIT ?"
        rows = conn.execute(q, (limit,)).fetchall()
        conn.close()
        return [dict(r) for r in rows]

    def dismiss(self, alert_id: int) -> bool:
        conn = assistant_storage.get_conn()
        conn.execute("UPDATE assistant_alerts SET dismissed=1 WHERE id=?", (alert_id,))
        conn.commit()
        conn.close()
        return True

    def dismiss_all(self) -> int:
        conn = assistant_storage.get_conn()
        cur = conn.execute("UPDATE assistant_alerts SET dismissed=1 WHERE dismissed=0")
        n = cur.rowcount
        conn.commit()
        conn.close()
        return n

    def start(self):
        if self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._loop())
        logger.info("Assistant alerts bus started")

    def stop(self):
        self._running = False


alerts_bus = AlertsBus()
