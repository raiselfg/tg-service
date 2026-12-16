from aiogram import Bot
from aiogram.exceptions import TelegramAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.repository import TgRepository
from app.schema import BindingCheckResponse, BindingResponse, TgResponse
from app.utils import generate_code, hash_code


class MessageDeliveryError(Exception):
    pass

class FailedToBind(Exception):
    pass


class TgService():
    def __init__(self, db: AsyncSession, bot: Bot, bot_username: str) -> None:
        self.repository = TgRepository(db)
        self.db = db
        self.bot = bot
        self.bot_username = bot_username

    async def send_message(self, text: str) -> TgResponse:
        try:
            async with self.db.begin():
                binding = await self.repository.get_chat_binding()
                if binding is None or binding.chat_id is None:
                    raise FailedToBind("No tg bind")
                chat_id = binding.chat_id
                
            msg = await self.bot.send_message(chat_id=chat_id, text=text)
        except TelegramAPIError as exc:
            raise MessageDeliveryError("Telegram message delivery failed") from exc

        return TgResponse.model_validate(msg)

    async def create_binding(self) -> BindingResponse:
        code: str = generate_code()
        code_hash: str = hash_code(code)

        async with self.db.begin():
            bind = await self.repository.create_binding(code_hash)
            if not bind:
                raise FailedToBind("Failed to generate tg binding")

        return BindingResponse(url=f"https://t.me/{self.bot_username}?start={code}")
    
    async def remove_binding(self) -> None:
        async with self.db.begin():
            await self.repository.remove_binding()

    async def confirm_binding(self, chat_id: str, code: str) -> bool:
        code_hash = hash_code(code)

        async with self.db.begin():
            confirmed = await self.repository.confirm_binding(chat_id=chat_id, code_hash=code_hash)

        return confirmed

    async def get_binding_status(self) -> BindingCheckResponse:
        binding = await self.repository.get_chat_binding()
        return BindingCheckResponse(status=binding is not None)
