# backend/app/notifications/telegram_bot.py
"""
Phase 20B — Telegram Real-Time Alert Engine.
100% free via Telegram Bot API + httpx (no external lib).
Sends: Trade signals, EOD PnL, DD warnings, Bandit arm changes.
"""

from datetime import datetime

import httpx
import pytz
from app.core.config import get_settings
from app.core.logger import setup_logger

logger = setup_logger(__name__)
IST = pytz.timezone("Asia/Kolkata")


class TelegramNotifier:
    API_BASE = "https://api.telegram.org/bot{token}/{method}"

    def __init__(self):
        import os

        from dotenv import load_dotenv

        load_dotenv("D:/tradox/.env")

        settings = get_settings()
        self.bot_token = (
            getattr(settings, "telegram_bot_token", None)
            or os.getenv("TELEGRAM_BOT_TOKEN", "")
        ).strip()
        self.chat_id = (
            getattr(settings, "telegram_chat_id", None)
            or os.getenv("TELEGRAM_CHAT_ID", "")
        ).strip()
        self.enabled = bool(self.bot_token and self.chat_id)

        if not self.enabled:
            logger.info(
                "Telegram disabled: set TELEGRAM_BOT_TOKEN and TELEGRAM_CHAT_ID in .env"
            )
        else:
            logger.info("Telegram notifier initialized and enabled")

    async def _send(self, text: str, parse_mode: str = "HTML") -> bool:
        if not self.enabled:
            return False
        url = self.API_BASE.format(token=self.bot_token, method="sendMessage")
        payload = {
            "chat_id": self.chat_id,
            "text": text,
            "parse_mode": parse_mode,
            "disable_web_page_preview": True,
        }
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                r = await client.post(url, json=payload)
                return r.status_code == 200
        except Exception as e:
            logger.error(f"Telegram send failed: {e}")
            return False

    async def send_trade_signal(self, signal: dict) -> bool:
        arm = signal.get("arm", "UNKNOWN")
        sym = signal.get("symbol", "")
        direction = signal.get("direction", "")
        entry = signal.get("entry", 0)
        sl = signal.get("sl", 0)
        t1 = signal.get("target1", 0)
        t2 = signal.get("target2", 0)
        conf = signal.get("confidence", 0)
        rr = signal.get("risk_reward", 0)
        leverage = signal.get("leverage", 1.0)
        mode = signal.get("compounding_mode", "GROWTH")

        emoji = "🟢" if direction == "BUY" else "🔴"
        text = (
            f"{emoji} <b>TRADOX SIGNAL — {sym}</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"📊 Direction: <b>{direction}</b>\n"
            f"💰 Entry: ₹{entry:,.2f}\n"
            f"🛑 SL: ₹{sl:,.2f}\n"
            f"🎯 T1: ₹{t1:,.2f} | T2: ₹{t2:,.2f}\n"
            f"📈 R:R = {rr:.1f} | Conf: {conf:.0f}%\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🧠 Bandit Arm: <b>{arm}</b>\n"
            f"⚡ Leverage: {leverage:.1f}x\n"
            f"📉 Mode: {mode}\n"
            f"⏰ {datetime.now(IST).strftime('%H:%M:%S IST')}"
        )
        return await self._send(text)

    async def send_eod_summary(self, summary: dict) -> bool:
        pnl = summary.get("daily_pnl", 0)
        equity = summary.get("equity", 0)
        dd = summary.get("drawdown_pct", 0)
        trades = summary.get("trades_today", 0)
        win_rate = summary.get("win_rate", 0)
        resolved = summary.get("audit_resolved", 0)
        accuracy = summary.get("audit_accuracy", 0)
        macro = summary.get("macro_regime", "UNKNOWN")

        emoji = "📈" if pnl >= 0 else "📉"
        text = (
            f"📋 <b>TRADOX EOD — {datetime.now(IST).strftime('%d %b %Y')}</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"{emoji} Daily P&L: <b>₹{pnl:,.2f}</b>\n"
            f"💼 Equity: ₹{equity:,.2f}\n"
            f"📉 Drawdown: {dd:.2f}%\n"
            f"🔄 Trades: {trades} | WR: {win_rate:.1f}%\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"🔬 Audit: {resolved} resolved | {accuracy:.1f}% accuracy\n"
            f"🌍 Macro: {macro}\n"
            f"⏰ {datetime.now(IST).strftime('%H:%M IST')}"
        )
        return await self._send(text)

    async def send_dd_warning(self, dd_pct: float, mode: str) -> bool:
        text = (
            f"⚠️ <b>DRAWDOWN ALERT</b>\n"
            f"━━━━━━━━━━━━━━━━━━━━\n"
            f"📉 DD: <b>{dd_pct:.2f}%</b>\n"
            f"🛡️ Mode: <b>{mode}</b>\n"
            f"Risk reduced to {50 if mode == 'RECOVERY' else 75}%\n"
            f"⏰ {datetime.now(IST).strftime('%H:%M IST')}"
        )
        return await self._send(text)


telegram = TelegramNotifier()
