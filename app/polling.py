import asyncio
import logging
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager, suppress

from aiogram import Bot, Dispatcher
from aiogram.exceptions import TelegramNetworkError
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.diagnostics import error_fields, log, trace_update
from app.telegram import create_bot_router


async def _run(dispatcher: Dispatcher, bot: Bot) -> None:
    # aiogram retries getUpdates, but not the initial getMe.
    while True:
        try:
            log("polling.starting", allowed_updates=dispatcher.resolve_used_update_types())
            await dispatcher.start_polling(
                bot,
                handle_signals=False,
                close_bot_session=False,
                handle_as_tasks=False,
            )
            return
        except TelegramNetworkError:
            log("polling.retry", level=logging.WARNING, delay_seconds=5)
            await asyncio.sleep(5)
        except Exception as exc:
            log("polling.crashed", level=logging.CRITICAL, **error_fields(exc))
            raise


@asynccontextmanager
async def polling(
    bot: Bot,
    session_factory: async_sessionmaker[AsyncSession],
    bot_username: str,
) -> AsyncGenerator[None]:
    dispatcher = Dispatcher(session_factory=session_factory, bot_username=bot_username)
    dispatcher.update.outer_middleware(trace_update)
    dispatcher.include_router(create_bot_router())
    task = asyncio.create_task(_run(dispatcher, bot), name="telegram-polling", eager_start=True)
    try:
        yield
    finally:
        log("polling.stopping")
        if not task.done():
            try:
                await dispatcher.stop_polling()
            except RuntimeError:  # Between attempts, no dispatcher is running.
                task.cancel()
        with suppress(asyncio.CancelledError):
            await task
        log("polling.stopped")
