import asyncio
from unittest.mock import AsyncMock
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from aiogram.methods import SendMessage

from app.main import app
from app.model import TelegramBinding
from app.service import TgService

pytestmark = pytest.mark.postgres
WEBHOOK = "/telegram/webhook"


@pytest.fixture
async def link(client):
    response = await client.post("/telegram/binding")
    assert response.status_code == 200
    return parse_qs(urlsplit(response.json()["url"]).query)["start"][0]


@pytest.mark.parametrize("secret", [None, "", "wrong"])
async def test_rejects_before_dispatch(
    client, update, link, secret, telegram, monkeypatch
):
    dispatch = AsyncMock()
    monkeypatch.setattr(app.state.dispatcher, "feed_update", dispatch)
    headers = {} if secret is None else {"X-Telegram-Bot-Api-Secret-Token": secret}
    response = await client.post(
        WEBHOOK, json=update(f"/start {link}"), headers=headers
    )
    assert response.status_code == 403
    dispatch.assert_not_awaited()
    telegram.assert_not_awaited()


async def test_malformed_update(client, headers, telegram):
    response = await client.post(WEBHOOK, json={"message": {}}, headers=headers)
    assert response.status_code == 422
    telegram.assert_not_awaited()


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("hello", "private"),
        ("/help", "private"),
        ("/start DEMO", "group"),
        ("/start DEMO", "supergroup"),
    ],
)
async def test_unrelated_messages_are_acknowledged(
    client, headers, update, telegram, text, kind
):
    response = await client.post(WEBHOOK, headers=headers, json=update(text, kind=kind))
    assert response.status_code == 204 and response.content == b""
    telegram.assert_not_awaited()


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("/start", "Открой ссылку подключения из админки."),
        ("/start bad", "Не удалось подключить чат. Проверь ссылку в админке."),
    ],
)
async def test_missing_or_invalid_code(
    client, headers, update, telegram, text, expected, link
):
    telegram.side_effect = None
    response = await client.post(WEBHOOK, headers=headers, json=update(text))
    assert response.status_code == 204
    telegram.assert_awaited_once()
    assert telegram.await_args.args[1].text == expected
    assert (await client.get("/telegram/binding")).json() == {"status": False}


async def test_webhook_commits_before_reply(
    client, sessions, headers, update, link, telegram
):
    async def inspect_reply(bot, method, **kwargs):
        assert isinstance(method, SendMessage)
        assert method.chat_id == 101 and method.text == "Telegram подключён."
        async with sessions() as db:
            row = await db.get(TelegramBinding, 1)
            assert row.is_active and row.chat_id == "101"

    telegram.side_effect = inspect_reply
    response = await client.post(
        WEBHOOK, headers=headers, json=update(f"/start {link}")
    )
    assert response.status_code == 204 and not response.content
    telegram.assert_awaited_once()
    assert (await client.get("/telegram/binding")).json() == {"status": True}


async def test_concurrent_updates_use_separate_sessions(
    client, headers, update, monkeypatch, telegram
):
    observed = {}
    barrier = asyncio.Barrier(2)

    async def confirm(self, chat_id, code):
        observed[chat_id] = self.db
        await barrier.wait()
        return True

    monkeypatch.setattr(TgService, "confirm_binding", confirm)
    telegram.side_effect = None
    async with asyncio.timeout(5):
        responses = await asyncio.gather(
            *(
                client.post(
                    WEBHOOK,
                    headers=headers,
                    json=update("/start DEMO", chat_id=i, update_id=i),
                )
                for i in (101, 102)
            )
        )
    assert [r.status_code for r in responses] == [204, 204]
    assert observed["101"] is not observed["102"]
    assert telegram.await_count == 2


@pytest.fixture
async def redelivery(client, sessions, headers, update, link, telegram):
    payload = update(f"/start {link}", update_id=900)
    telegram.side_effect = [TimeoutError("delivery timed out"), None]
    # Capture what an HTTP caller sees when the first reply raises after commit.
    transport = httpx.ASGITransport(app=app, raise_app_exceptions=False)
    async with httpx.AsyncClient(transport=transport, base_url="http://test") as http:
        first = await http.post(WEBHOOK, headers=headers, json=payload)
    assert first.status_code in (204, 500)
    telegram.assert_awaited_once()
    async with sessions() as db:
        assert (await db.get(TelegramBinding, 1)).chat_id == "101"
    retry = await client.post(WEBHOOK, headers=headers, json=payload)
    assert retry.status_code == 204
    return [call.args[1].text for call in telegram.await_args_list]


async def test_timeout_and_retry_preserve_binding(redelivery, sessions):
    async with sessions() as db:
        row = await db.get(TelegramBinding, 1)
        assert row.is_active and row.chat_id == "101"


@pytest.mark.xfail(
    strict=True,
    raises=AssertionError,
    reason="Repeat /start reports failure after commit",
)
async def test_retry_never_contradicts_success(redelivery):
    # A duplicate can be ignored or answered with the original confirmation.
    assert redelivery in (["Telegram подключён."], ["Telegram подключён."] * 2)
