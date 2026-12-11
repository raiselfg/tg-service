import asyncio
from contextlib import asynccontextmanager

from aiogram import Bot, Dispatcher
from aiogram.client.session.aiohttp import AiohttpSession
from fastapi import FastAPI

from app.bot import router as bot_router
from app.config import get_settings
from app.db import create_database


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    app.state.settings = settings

    database = create_database(settings)
    app.state.session_factory = database.session_factory
    
    async with AiohttpSession(proxy=settings.telegram_proxy_url.get_secret_value()) as proxy_session:
        bot = Bot(token=settings.telegram_bot_token.get_secret_value(), session=proxy_session)
        app.state.telegram_bot = bot

        try:
            await bot.me()

            dispatcher = Dispatcher()
            dispatcher.include_router(bot_router)
            polling_started = asyncio.Event()

            async def mark_polling_started() -> None:
                polling_started.set()

            dispatcher.startup.register(mark_polling_started)

            async with asyncio.TaskGroup() as tasks:
                polling_task = tasks.create_task(
                    dispatcher.start_polling(
                        bot,
                        session_factory=database.session_factory,
                        bot_username=settings.telegram_bot_username,
                        handle_signals=False,
                        close_bot_session=False,
                    )
                )
                await polling_started.wait()
                try:
                    yield
                finally:
                    if not polling_task.done():
                        await dispatcher.stop_polling()
        finally:
            await database.engine.dispose()
