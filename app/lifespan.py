from contextlib import asynccontextmanager

from aiogram import Dispatcher
from fastapi import FastAPI

from app.telegram import create_bot_router, create_bot
from app.config import get_settings
from app.db import create_database


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    app.state.settings = settings

    database = create_database(settings)
    app.state.session_factory = database.session_factory

    try:
        dispatcher = Dispatcher()
        dispatcher.include_router(create_bot_router())
        app.state.dispatcher = dispatcher

        async with create_bot(settings) as bot:
            app.state.telegram_bot = bot
            yield
    finally:
        await database.engine.dispose()
