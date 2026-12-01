import asyncio
from datetime import datetime

import pytz
from app.core.config import load_yaml_config
from app.core.logger import setup_logger
from app.reports.weekly_report import weekly_report

logger = setup_logger(__name__)
IST = pytz.timezone("Asia/Kolkata")


class ReportsScheduler:
    def __init__(self):
        cfg = load_yaml_config("reports_config.yaml")["reports"]["weekly"]
        self.enabled = bool(cfg["enabled"])
        self.dow = int(cfg["day_of_week"])
        self.time_ist = cfg["time_ist"]  # "HH:MM"
        self._task = None
        self._running = False

    async def _loop(self):
        while self._running:
            try:
                now = datetime.now(IST)
                hm = now.strftime("%H:%M")
                if now.weekday() == self.dow and hm == self.time_ist:
                    logger.info("Weekly report auto-trigger")
                    weekly_report.generate()
                    weekly_report.email_last()
                    await asyncio.sleep(70)
            except Exception as e:
                logger.error(f"weekly loop err: {e}")
            await asyncio.sleep(30)

    def start(self):
        if not self.enabled or self._running:
            return
        self._running = True
        self._task = asyncio.create_task(self._loop())
        logger.info("Weekly report scheduler started")

    def stop(self):
        self._running = False


reports_scheduler = ReportsScheduler()
