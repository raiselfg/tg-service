from datetime import datetime

from sqlalchemy import Integer, Boolean, CheckConstraint, DateTime, String
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from app.utils import calc_link_expiration


class Base(DeclarativeBase):
    pass

class TelegramBinding(Base):
    __tablename__ = "telegram_binding"
    __table_args__ = (CheckConstraint("id = 1", name="chk_telegram_binding_singleton"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, default=1)
    chat_id: Mapped[str | None] = mapped_column(String, nullable=True)
    code_hash: Mapped[str | None] = mapped_column(String(64), nullable=True)
    link_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=calc_link_expiration)
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)