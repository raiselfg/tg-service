from typing import Annotated

from aiogram import Bot
from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.db import get_db
from app.service import TgService

DbDep = Annotated[AsyncSession, Depends(get_db)]


async def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


SettingsDep = Annotated[Settings, Depends(get_app_settings)]

async def get_bot(request: Request) -> Bot:
    return request.app.state.telegram_bot

BotDep = Annotated[Bot, Depends(get_bot)]

async def get_tg_service(db: DbDep, bot: BotDep, settings: SettingsDep) -> TgService:
    return TgService(db, bot, bot_username=settings.telegram_bot_username)

TgServiceDep = Annotated[TgService, Depends(get_tg_service)]