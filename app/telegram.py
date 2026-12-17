from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from aiogram import F, Bot, Router
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ChatType
from aiogram.filters import CommandObject, CommandStart
from aiogram.types import Message

from app.config import Settings
from app.service import TgService

def create_bot_router() -> Router:
    router = Router()

    _ = router.message.register(
        handle_start,
        CommandStart(),
        F.chat.type == ChatType.PRIVATE,
    )

    return router

@asynccontextmanager
async def create_bot(settings: Settings) -> AsyncGenerator[Bot]:
    async with AiohttpSession(
        proxy=settings.telegram_proxy_url.get_secret_value(),
    ) as session:
        bot = Bot(
            token=settings.telegram_bot_token.get_secret_value(),
            session=session,
        )

        yield bot

async def handle_start(message: Message, command: CommandObject, service: TgService) -> None:
    code = command.args
    if not code:
        await message.answer("Открой ссылку подключения из админки.")
        return

    confirmed = await service.confirm_binding(
        chat_id=str(message.chat.id),
        code=code,
    )

    if confirmed:
        await message.answer("Telegram подключён.")
    else:
        await message.answer("Не удалось подключить чат. Проверь ссылку в админке.")

async def register_webhook(bot: Bot, settings: Settings) -> None:
    registered = await bot.set_webhook(
        url=settings.telegram_webhook_url,
        secret_token=settings.telegram_webhook_secret.get_secret_value(),
        allowed_updates=["message"],
        drop_pending_updates=False,
        request_timeout=10,
        max_connections=10,
    )

    if not registered:
        raise SystemExit("Webhook registration failed")

    print("Webhook was succesfully registred")

async def show_webhook_info(bot: Bot) -> None:
    info = await bot.get_webhook_info(request_timeout=10)
    
    if not info.url:
        print("Webhook is not configured")
        return
    
    print(
        f"URL: {info.url}\n"
        f"Allowed updates: {info.allowed_updates}\n"
        f"Pending updates: {info.pending_update_count}\n"
        f"Last error: {info.last_error_message}\n"
        f"Max connections: {info.max_connections}"
    )
