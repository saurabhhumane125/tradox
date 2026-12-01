import asyncio
import json
import shutil
from datetime import datetime

import psutil

from app.core.config import load_yaml_config
from app.core.logger import setup_logger
from app.core.inference_executor import maintenance_work
from app.monitoring.alert_manager import alert_manager
from app.monitoring.storage import monitoring_storage

logger = setup_logger(__name__)


class SystemHealth:
    def __init__(self):
        cfg = load_yaml_config("monitoring_config.yaml")
        self.interval = int(cfg["monitoring"]["system_health_interval_seconds"])
        self.th = cfg["thresholds"]
        self._task = None
        self._running = False
        self._last_api_latency_ms: float = 0.0

    def record_api_latency(self, ms: float):
        self._last_api_latency_ms = float(ms)

    def _gpu_pct(self) -> float | None:
        try:
            import pynvml  # optional

            pynvml.nvmlInit()
            h = pynvml.nvmlDeviceGetHandleByIndex(0)
            util = pynvml.nvmlDeviceGetUtilizationRates(h)
            return float(util.gpu)
        except Exception:
            return None

    def _ws_state(self) -> tuple[int, str | None]:
        try:
            from app.data_engine.broker.upstox_websocket import upstox_websocket

            connected = 1 if getattr(upstox_websocket, "_is_connected", False) else 0
            last_ts = getattr(upstox_websocket, "_last_message_ts", None)
            return connected, (
                last_ts.isoformat() if hasattr(last_ts, "isoformat") else last_ts
            )
        except Exception:
            return 0, None

    def snapshot(self) -> dict:
        cpu = psutil.cpu_percent(interval=0.2)
        ram = psutil.virtual_memory().percent
        try:
            du = shutil.disk_usage("D:/")
            disk = round(du.used / du.total * 100.0, 2)
        except Exception:
            disk = 0.0
        gpu = self._gpu_pct()
        ws_connected, ws_last = self._ws_state()

        snap = {
            "ts": datetime.utcnow().isoformat(),
            "cpu_pct": cpu,
            "ram_pct": ram,
            "disk_pct": disk,
            "gpu_pct": gpu,
            "api_latency_ms": self._last_api_latency_ms,
            "ws_connected": ws_connected,
            "ws_last_msg_ts": ws_last,
        }

        conn = monitoring_storage.get_conn()
        try:
            conn.execute(
                """INSERT INTO health_snapshots
                   (cpu_pct, ram_pct, disk_pct, gpu_pct, api_latency_ms, ws_connected, ws_last_msg_ts, extra_json)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    cpu,
                    ram,
                    disk,
                    gpu,
                    self._last_api_latency_ms,
                    ws_connected,
                    ws_last,
                    json.dumps({}),
                ),
            )
            conn.commit()
        finally:
            conn.close()

        self._check_thresholds(snap)
        return snap

    def _check_thresholds(self, s: dict):
        if s["cpu_pct"] >= self.th["cpu_pct"]:
            alert_manager.emit(
                "warning",
                "system",
                "High CPU",
                f"CPU {s['cpu_pct']}%",
                dedupe_key="sys:cpu",
            )
        if s["ram_pct"] >= self.th["ram_pct"]:
            alert_manager.emit(
                "warning",
                "system",
                "High RAM",
                f"RAM {s['ram_pct']}%",
                dedupe_key="sys:ram",
            )
        if s["disk_pct"] >= self.th["disk_pct"]:
            alert_manager.emit(
                "critical",
                "system",
                "Disk almost full",
                f"Disk {s['disk_pct']}%",
                dedupe_key="sys:disk",
            )
        if s["api_latency_ms"] and s["api_latency_ms"] >= self.th["api_latency_ms"]:
            alert_manager.emit(
                "warning",
                "system",
                "Slow API",
                f"{s['api_latency_ms']} ms",
                dedupe_key="sys:api_lat",
            )

    def latest(self, limit: int = 30) -> list[dict]:
        conn = monitoring_storage.get_conn()
        try:
            rows = conn.execute(
                "SELECT * FROM health_snapshots ORDER BY id DESC LIMIT ?", (limit,)
            ).fetchall()
            return [dict(r) for r in rows]
        finally:
            conn.close()

    async def loop(self):
        self._running = True
        while self._running:
            try:
                await maintenance_work.run(self.snapshot)
            except Exception as e:
                logger.error(f"system_health loop error: {e}")
            await asyncio.sleep(self.interval)

    def start(self):
        if self._task and not self._task.done():
            return
        self._task = asyncio.create_task(self.loop())
        logger.info("SystemHealth loop started")

    def stop(self):
        self._running = False


system_health = SystemHealth()
