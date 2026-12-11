from aiogram import Bot, F, Router
from aiogram.enums import ChatType
from aiogram.filters import CommandObject, CommandStart
from aiogram.types import Message
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.service import TgService

router = Router()


@router.message(CommandStart(), F.chat.type == ChatType.PRIVATE)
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
        service = TgService(db=db, bot=bot, bot_username=bot_username)
        confirmed = await service.confirm_binding(
            chat_id=str(message.chat.id),
            code=code,
        )

    if confirmed:
        await message.answer("Telegram подключён.")
    else:
        await message.answer("Не удалось подключить чат. Проверь ссылку в админке.")