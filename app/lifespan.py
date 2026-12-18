from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.telegram import create_bot
from app.config import get_settings
from app.db import create_database
from app.diagnostics import configure_logging
from app.polling import polling


@asynccontextmanager
async def lifespan(app: FastAPI):
    configure_logging()
    settings = get_settings()
    app.state.settings = settings

    database = create_database(settings)
    app.state.session_factory = database.session_factory

    try:
        async with create_bot(settings) as bot:
            app.state.telegram_bot = bot
            async with polling(bot, database.session_factory, settings.telegram_bot_username):
                yield
    finally:
        await database.engine.dispose()
