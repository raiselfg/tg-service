import asyncio
import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager, suppress

from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramNetworkError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.telegram import create_bot_router

logger = logging.getLogger(__name__)


async def _run(dispatcher: Dispatcher, bot: Bot) -> None:
    # aiogram retries getUpdates, but not the initial getMe.
    while True:
        try:
            await dispatcher.start_polling(
                bot,
                handle_signals=False,
                close_bot_session=False,
                handle_as_tasks=False,
            )
            return
        except TelegramNetworkError:
            logger.warning("Telegram unavailable; retrying polling in 5 seconds")
            await asyncio.sleep(5)
        except Exception:
            logger.exception("Telegram polling stopped unexpectedly")
            raise


@asynccontextmanager
async def polling(
    bot: Bot,
    session_factory: async_sessionmaker[AsyncSession],
    bot_username: str,
) -> AsyncIterator[None]:
    dispatcher = Dispatcher(session_factory=session_factory, bot_username=bot_username)
    dispatcher.include_router(create_bot_router())
    task = asyncio.create_task(
        _run(dispatcher, bot), name="telegram-polling", eager_start=True
    )
    try:
        yield
    finally:
        if not task.done():
            # No active dispatcher while waiting to retry a failed connection.
            with suppress(RuntimeError):
                await dispatcher.stop_polling()
            task.cancel()
        with suppress(asyncio.CancelledError):
            await task
