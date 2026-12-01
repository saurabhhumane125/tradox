from app.core.config import get_settings
from telethon import TelegramClient

s = get_settings()
client = TelegramClient("test_session", int(s.telegram_api_id), s.telegram_api_hash)


async def main():
    await client.start(phone=s.telegram_phone)
    print("Logged in")


import asyncio

asyncio.run(main())
