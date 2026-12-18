from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

from aiogram import F, Bot, Router
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.enums import ChatType
from aiogram.filters import CommandObject, CommandStart
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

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


async def handle_start(
    message: Message,
    command: CommandObject,
    bot: Bot,
    session_factory: async_sessionmaker[AsyncSession],
    bot_username: str,
) -> None:
    code = command.args
    if not code:
        await message.answer("Открой ссылку подключения из админки.")
        return

    async with session_factory() as db:
        service = TgService(db, bot, bot_username)
        confirmed = await service.confirm_binding(chat_id=str(message.chat.id), code=code)

    if confirmed:
        await message.answer("Telegram подключён.")
    else:
        await message.answer("Не удалось подключить чат. Проверь ссылку в админке.")
