from aiogram.types import Update
from fastapi import APIRouter, Depends, HTTPException, status

from app.api.dependencies import BotDep, DispatcherDep, TgServiceDep, verify_api_key, verify_webhook_secret
from app.schema import BindingCheckResponse, BindingResponse, TgRequest, TgResponse
from app.service import FailedToBind, MessageDeliveryError


router = APIRouter(prefix="/telegram", tags=["telegram"], dependencies=[Depends(verify_api_key)])
webhook_router = APIRouter(prefix="/telegram/webhook", tags=["telegram-webhook"], dependencies=[Depends(verify_webhook_secret)])

@webhook_router.post("", status_code=status.HTTP_204_NO_CONTENT)
async def webhook(payload: Update, dispatcher: DispatcherDep, bot: BotDep, service: TgServiceDep):
    await dispatcher.feed_update(bot=bot, update=payload, service=service)

@router.post("/message", response_model=TgResponse, status_code=status.HTTP_200_OK)
async def send_message(payload: TgRequest, service: TgServiceDep) -> TgResponse:
    try:
        return await service.send_message(payload.text)
    except MessageDeliveryError:
        raise HTTPException(
            status_code=502,
            detail="Could not send message through Telegram",
        )
    except FailedToBind:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Admin is not binded to Telegram",
        )

@router.post(path="/binding", response_model=BindingResponse, status_code=status.HTTP_200_OK)
async def bind(service: TgServiceDep) -> BindingResponse:
    try:
        return await service.create_binding()
    except FailedToBind:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Admin is already binded to Telegram",
        )

@router.delete(path="/binding", status_code=status.HTTP_204_NO_CONTENT)
async def remove_binding(service: TgServiceDep) -> None:
    await service.remove_binding()

@router.get(path="/binding", response_model=BindingCheckResponse, status_code=status.HTTP_200_OK)
async def get_bind(service: TgServiceDep) -> BindingCheckResponse:
    return await service.get_binding_status()
