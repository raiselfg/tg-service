from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import SendMessage
from sqlalchemy.ext.asyncio import AsyncSession

from app.service import FailedToBind, MessageDeliveryError, TgService


@pytest.fixture
def service():
    bot = Mock(send_message=AsyncMock())
    db = AsyncSession()
    service = TgService(db, bot, "offline_test_bot")
    service.repository = AsyncMock()
    return service


@pytest.mark.parametrize("binding", [None, SimpleNamespace(chat_id=None)])
async def test_unbound_does_not_send(service, binding):
    service.repository.get_chat_binding.return_value = binding
    with pytest.raises(FailedToBind):
        await service.send_message("Hello")
    service.bot.send_message.assert_not_awaited()
    assert not service.db.in_transaction()


async def test_send_outside_transaction(service):
    service.repository.get_chat_binding.return_value = SimpleNamespace(chat_id="101")

    async def deliver(chat_id, text):
        assert not service.db.in_transaction()
        return SimpleNamespace(text=text, private_data="not for API")

    service.bot.send_message.side_effect = deliver
    result = await service.send_message("Hello")
    service.bot.send_message.assert_awaited_once_with(chat_id="101", text="Hello")
    assert result.model_dump() == {"text": "Hello"}


async def test_delivery_error_preserves_original_cause(service):
    service.repository.get_chat_binding.return_value = SimpleNamespace(chat_id="101")
    failure = TelegramBadRequest(
        method=SendMessage(chat_id="101", text="Hello"), message="offline"
    )
    service.bot.send_message.side_effect = failure
    with pytest.raises(MessageDeliveryError) as error:
        await service.send_message("Hello")
    assert error.value.__cause__ is failure
    assert not service.db.in_transaction()


async def test_rejected_insert_ends_transaction(service):
    service.repository.create_binding.return_value = False
    with pytest.raises(FailedToBind):
        await service.create_binding()
    assert not service.db.in_transaction()


@pytest.mark.postgres
@pytest.mark.parametrize(
    ("body", "status"),
    [
        ({}, 422),
        ({"text": "ab"}, 422),
        ({"text": "x" * 256}, 422),
        ({"text": "hey"}, 409),
    ],
)
async def test_message_validation_and_missing_binding(client, telegram, body, status):
    response = await client.post("/telegram/message", json=body)
    assert response.status_code == status
    telegram.assert_not_awaited()


@pytest.mark.postgres
@pytest.mark.parametrize("fail", [False, True])
async def test_message_http_contract(client, sessions, telegram, fail):
    from app.model import TelegramBinding

    async with sessions.begin() as db:
        db.add(TelegramBinding(chat_id="101", is_active=True))

    async def send(bot, method, **kwargs):
        assert isinstance(method, SendMessage)
        assert str(method.chat_id) == "101" and method.text == "Hello"
        if fail:
            raise TelegramBadRequest(method=method, message="private upstream details")
        return SimpleNamespace(text=method.text)

    telegram.side_effect = send
    response = await client.post("/telegram/message", json={"text": "Hello"})
    telegram.assert_awaited_once()
    if fail:
        assert response.status_code == 502
        assert "private upstream details" not in response.text
    else:
        assert response.status_code == 200 and response.json() == {"text": "Hello"}
