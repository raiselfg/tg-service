from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.dialects.postgresql import insert

from app.model import TelegramBinding


class TgRepository:
    def __init__(self, db: AsyncSession) -> None:
        self.db: AsyncSession = db

    async def create_binding(self, code_hash: str) -> bool:
        insert_stmt = insert(TelegramBinding).values(code_hash=code_hash)

        stmt = (
            insert_stmt.on_conflict_do_update(
                index_elements=[TelegramBinding.id],
                set_={
                    "code_hash": insert_stmt.excluded.code_hash,
                    "link_expires_at": insert_stmt.excluded.link_expires_at
                },
                where=TelegramBinding.is_active.is_(False),
            )
            .returning(TelegramBinding.id)
        )

        result = await self.db.execute(stmt)
        binding_id = result.scalar_one_or_none()
        return binding_id is not None

    async def confirm_binding(self, chat_id: str, code_hash: str) -> bool:
        stmt = (
            update(TelegramBinding)
            .where(
                TelegramBinding.id == 1,
                TelegramBinding.is_active.is_(False),
                TelegramBinding.code_hash == code_hash,
                TelegramBinding.link_expires_at > func.now()    
            )
            .values(chat_id=chat_id, is_active=True)
            .returning(TelegramBinding.id)
        )

        result = await self.db.execute(stmt)
        binding_id = result.scalar_one_or_none()
        return binding_id is not None

    async def remove_binding(self) -> None:
        stmt = (
            update(TelegramBinding)
            .where(
                TelegramBinding.id == 1,
                TelegramBinding.is_active.is_(True),
                TelegramBinding.chat_id.is_not(None)
            )
            .values(chat_id=None, code_hash=None, is_active=False, link_expires_at=func.now())
        )

        await self.db.execute(stmt)

    async def get_chat_binding(self) -> TelegramBinding | None:
        stmt = select(TelegramBinding).where(TelegramBinding.chat_id.is_not(None))

        result = await self.db.execute(stmt)

        binding = result.scalar_one_or_none()

        return binding