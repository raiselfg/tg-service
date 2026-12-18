from collections.abc import AsyncIterator
import hmac
from typing import Annotated

from aiogram import Bot, Dispatcher
from fastapi import Depends, HTTPException, Header, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import Settings
from app.service import TgService

async def get_db(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.session_factory() as session:
        yield session

DbDep = Annotated[AsyncSession, Depends(get_db)]

async def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


SettingsDep = Annotated[Settings, Depends(get_app_settings)]

async def get_bot(request: Request) -> Bot:
    return request.app.state.telegram_bot

BotDep = Annotated[Bot, Depends(get_bot)]

async def get_dispatcher(request: Request) -> Dispatcher:
    return request.app.state.dispatcher

DispatcherDep = Annotated[Dispatcher, Depends(get_dispatcher)]

async def get_tg_service(db: DbDep, bot: BotDep, settings: SettingsDep) -> TgService:
    return TgService(db=db, bot=bot, bot_username=settings.telegram_bot_username)

TgServiceDep = Annotated[TgService, Depends(get_tg_service)]

async def verify_webhook_secret(settings: SettingsDep, secret: Annotated[str | None, Header(alias="X-Telegram-Bot-Api-Secret-Token")] = None) -> None:
    if not secret or not hmac.compare_digest(secret, settings.telegram_webhook_secret.get_secret_value()):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN)

async def verify_api_key(settings: SettingsDep, api_key: Annotated[str | None, Header(alias="x-api-key")] = None) -> None:
    if not api_key or not hmac.compare_digest(api_key, settings.api_key.get_secret_value()):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN)