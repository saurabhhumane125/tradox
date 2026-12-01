from __future__ import annotations

import hashlib
from datetime import datetime, timezone
from typing import Any

from telethon import TelegramClient, events
from telethon.sessions import StringSession

from app.core.config import get_settings, load_yaml_config
from app.core.logger import setup_logger
from app.news_engine.models import RawNews
from app.news_engine.news_db import news_db
from app.news_engine.processing.news_processor import news_processor

logger = setup_logger(__name__)


class TelegramListener:
    """
    Ingests messages from configured Telegram channels.

    Flow:

        Telegram
            ↓
        RawNews
            ↓
        NewsDB deduplication
            ↓
        NewsProcessor
            ↓
        processed_news
    """

    def __init__(self):
        settings = get_settings()
        cfg = load_yaml_config("news_config.yaml")

        telegram_cfg = cfg.get(
            "sources",
            {},
        ).get(
            "telegram",
            {},
        )

        self.api_id = int(
            getattr(
                settings,
                "telegram_api_id",
                0,
            )
            or 0
        )

        self.api_hash = str(
            getattr(
                settings,
                "telegram_api_hash",
                "",
            )
            or ""
        )

        self.phone = str(
            getattr(
                settings,
                "telegram_phone",
                "",
            )
            or ""
        )

        self.session_string = str(
            getattr(
                settings,
                "telegram_session_string",
                "",
            )
            or ""
        )

        self.enabled = bool(
            telegram_cfg.get(
                "enabled",
                False,
            )
        )

        self.trust_score = float(
            telegram_cfg.get(
                "trust_score",
                0.6,
            )
        )

        self.channels = [
            str(channel).strip().lstrip("@")
            for channel in telegram_cfg.get(
                "channels",
                [],
            )
            if str(channel).strip()
        ]

        session = (
            StringSession(self.session_string)
            if self.session_string
            else StringSession()
        )

        self.client: Any = TelegramClient(
            session,
            self.api_id,
            self.api_hash,
        )

        self._resolved_channels: list[Any] = []
        self._handler_registered = False

    @staticmethod
    def _make_id(
        channel_id: Any,
        message_id: Any,
    ) -> str:
        """
        Create a globally deterministic Telegram message ID.
        """
        value = f"telegram:{channel_id}:{message_id}"

        return hashlib.sha256(value.encode("utf-8")).hexdigest()

    @staticmethod
    def _message_url(
        username: str,
        message_id: Any,
    ) -> str:
        return f"https://t.me/{username}/{message_id}"

    @staticmethod
    def _published_at(
        message: Any,
    ) -> str:
        """
        Return the Telegram message timestamp in UTC.

        Returns an empty string if Telegram does not provide
        a usable timestamp.
        """
        message_date = getattr(
            message,
            "date",
            None,
        )

        if not isinstance(
            message_date,
            datetime,
        ):
            return ""

        if message_date.tzinfo is None:
            message_date = message_date.replace(tzinfo=timezone.utc)

        return message_date.astimezone(timezone.utc).isoformat()

    async def _resolve_channels(self) -> None:
        """
        Resolve only the channels configured in news_config.yaml.
        """
        self._resolved_channels.clear()

        for channel in self.channels:
            try:
                entity = await self.client.get_entity(channel)

                self._resolved_channels.append(entity)

                logger.info(f"Telegram channel enabled: @{channel}")

            except Exception as exc:
                logger.warning(f"Telegram channel unavailable @{channel}: {exc}")

    async def _handle_message(
        self,
        event: Any,
    ) -> None:
        """
        Convert one Telegram message into RawNews,
        persist it, and process it if it is new.
        """
        try:
            message = getattr(
                event,
                "message",
                None,
            )

            if message is None:
                return

            text = str(
                getattr(
                    message,
                    "message",
                    "",
                )
                or ""
            ).strip()

            if not text:
                return

            published_at = self._published_at(message)

            if not published_at:
                logger.warning("Skipping Telegram message without a valid timestamp")
                return

            chat = await event.get_chat()

            channel_id = getattr(
                chat,
                "id",
                None,
            )

            message_id = getattr(
                message,
                "id",
                None,
            )

            if channel_id is None or message_id is None:
                return

            raw_id = self._make_id(
                channel_id,
                message_id,
            )

            username = str(
                getattr(
                    chat,
                    "username",
                    "",
                )
                or ""
            ).strip()

            if username:
                url = self._message_url(
                    username,
                    message_id,
                )
            else:
                url = f"telegram://{channel_id}/{message_id}"

            title = text.splitlines()[0].strip()

            if not title:
                return

            title = title[:200]

            channel_name = str(
                getattr(
                    chat,
                    "title",
                    "",
                )
                or username
                or "telegram"
            ).strip()

            news = RawNews(
                source="TELEGRAM",
                title=title,
                content=text[:4000],
                url=url,
                published_at=published_at,
                trust_score=self.trust_score,
                raw_id=raw_id,
                source_type="social",
                source_name=channel_name,
                source_id=(f"{channel_id}:{message_id}"),
            )

            # save_raw() is the atomic deduplication boundary.
            if not news_db.save_raw(news):
                return

            logger.info(f"Telegram news ingested: {channel_name}")

            try:
                processed = await news_processor.process(news)

                if processed is not None:
                    logger.info(f"Telegram news processed: {channel_name}")

            except Exception as exc:
                logger.error(f"Telegram news processing error: {exc}")

        except Exception as exc:
            logger.error(f"Telegram message handling error: {exc}")

    def _register_handler(self) -> None:
        """
        Register the Telegram event handler once.
        """
        if self._handler_registered:
            return

        @self.client.on(events.NewMessage(chats=self._resolved_channels))
        async def handler(event: Any):
            await self._handle_message(event)

        self._handler_registered = True

    async def start(self) -> None:
        """
        Start the Telegram listener.
        """
        if not self.enabled:
            logger.info("Telegram listener disabled")
            return

        if not self.api_id or not self.api_hash:
            logger.warning(
                "Telegram API ID or Hash not configured — skipping listener start"
            )
            return

        if not self.channels:
            logger.warning("No Telegram channels configured — skipping listener start")
            return

        try:
            await self.client.start(phone=self.phone)

            await self._resolve_channels()

            if not self._resolved_channels:
                logger.warning("No configured Telegram channels could be resolved")
                return

            self._register_handler()

            logger.info(
                "Telegram listener started for "
                f"{len(self._resolved_channels)} "
                "configured channels"
            )

            await self.client.run_until_disconnected()

        except Exception as exc:
            logger.error(f"Telegram listener error: {exc}")

    async def stop(self) -> None:
        """
        Stop the Telegram client cleanly.
        """
        if self.client.is_connected():
            await self.client.disconnect()


telegram_listener = TelegramListener()
