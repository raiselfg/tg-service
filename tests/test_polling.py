import asyncio
import json
import logging
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.exceptions import TelegramConflictError, TelegramNetworkError
from aiogram.methods import GetMe, GetUpdates, SendMessage
from aiogram.types import BotFullInfo, Update

from app.main import app


def identity():
    return BotFullInfo.model_construct(
        id=123456, is_bot=True, first_name="Offline", username="offline_test_bot"
    )


@pytest.mark.postgres
async def test_polling_binding_and_shutdown(monkeypatch, db_settings, telegram, update, caplog):
    monkeypatch.setattr("app.lifespan.get_settings", lambda: db_settings)
    monkeypatch.setattr(AiohttpSession, "make_request", telegram)
    incoming = asyncio.Queue()
    replies = asyncio.Queue()
    stopped = asyncio.Event()
    offsets = []

    async def request(bot, method, **kwargs):
        if isinstance(method, GetMe):
            return identity()

        if isinstance(method, GetUpdates):
            assert method.allowed_updates == ["message"]
            offsets.append(method.offset)
            try:
                return [Update.model_validate(await incoming.get(), context={"bot": bot})]
            except asyncio.CancelledError:
                stopped.set()
                raise
        assert isinstance(method, SendMessage)
        replies.put_nowait(method.text)
        return True

    telegram.side_effect = request
    async with asyncio.timeout(10), app.router.lifespan_context(app):
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="http://test"
        ) as client:
            assert (await client.post("/telegram/webhook", json={})).status_code == 404
            assert (await client.get("/telegram/binding")).status_code == 403
            client.headers["X-API-Key"] = db_settings.api_key.get_secret_value()
            response = await client.post("/telegram/binding")
            assert response.status_code == 200
            code = parse_qs(urlsplit(response.json()["url"]).query)["start"][0]
            await incoming.put(update("/start", update_id=10))
            assert await replies.get() == "Открой ссылку подключения из админки."
            await incoming.put(update(f"/start {code}", kind="group", update_id=11))
            await incoming.put(update("hello", update_id=12))
            await incoming.put(update("/start bad", update_id=13))
            assert await replies.get() == "Не удалось подключить чат. Проверь ссылку в админке."
            assert (await client.get("/telegram/binding")).json() == {"status": False}
            await incoming.put(update(f"/start {code}", update_id=14))
            assert await replies.get() == "Telegram подключён."
            assert (await client.get("/telegram/binding")).json() == {"status": True}
            assert offsets == [None, 11, 12, 13, 14, 15]
    assert stopped.is_set()
    events = [json.loads(r.message) for r in caplog.records if r.name == "tg-service"]
    assert any(e["event"] == "update.ignored" and e["update_id"] == 11 for e in events)
    assert any(e["event"] == "binding.confirmed" and e["update_id"] == 14 for e in events)
    assert any(e["event"] == "telegram.ok" and e["method"] == "sendMessage" and e["update_id"] == 10 for e in events)
    assert code not in caplog.text
    assert [type(c.args[1]) for c in telegram.await_args_list[:2]] == [GetMe, GetUpdates]


async def test_polling_recovers_after_proxy_failure(monkeypatch, settings, telegram):
    monkeypatch.setattr("app.lifespan.get_settings", lambda: settings)
    monkeypatch.setattr(AiohttpSession, "make_request", telegram)
    connected = asyncio.Event()

    async def request(bot, method, **kwargs):
        if telegram.await_count == 1:
            raise TelegramNetworkError(method=method, message="proxy offline")
        if isinstance(method, GetMe):
            return identity()
        assert isinstance(method, GetUpdates)
        connected.set()
        await asyncio.Future()

    telegram.side_effect = request
    async with asyncio.timeout(10), app.router.lifespan_context(app):
        await connected.wait()
    assert telegram.await_count == 3


async def test_polling_diagnostics(monkeypatch, settings, telegram, update, caplog):
    monkeypatch.setattr("app.lifespan.get_settings", lambda: settings)
    monkeypatch.setattr(AiohttpSession, "make_request", telegram)
    caplog.set_level(logging.INFO, logger="tg-service")
    done = asyncio.Event()
    responses = iter(["conflict", "empty", "empty", "start", "done"])

    async def request(bot, method, **kwargs):
        if isinstance(method, GetMe):
            return identity()
        if isinstance(method, SendMessage):
            raise TelegramNetworkError(method=method, message="private-proxy-data")
        match next(responses):
            case "conflict":
                raise TelegramConflictError(method=method, message="other getUpdates request private-data")
            case "empty":
                return []
            case "start":
                return [Update.model_validate(update("/start", update_id=42), context={"bot": bot})]
            case "done":
                done.set()
                await asyncio.Future()

    telegram.side_effect = request
    async with asyncio.timeout(6), app.router.lifespan_context(app):
        await done.wait()
    events = [json.loads(r.message) for r in caplog.records if r.name == "tg-service"]
    assert any(e.get("reason") == "another_poller" for e in events)
    assert sum(e["event"] == "polling.heartbeat" for e in events) == 1
    assert any(e["event"] == "telegram.failed" and e["method"] == "sendMessage" and e["update_id"] == 42 for e in events)
    assert "private-data" not in caplog.text
    assert "private-proxy-data" not in caplog.text
