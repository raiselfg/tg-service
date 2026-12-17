import asyncio
from urllib.parse import parse_qs, urlsplit

import pytest
from sqlalchemy import func, select, update

from app.main import app
from app.model import TelegramBinding
from app.repository import TgRepository
from app.service import TgService
from app.utils import hash_code

pytestmark = pytest.mark.postgres
BINDING = "/telegram/binding"


async def create_code(client):
    response = await client.post(BINDING)
    assert response.status_code == 200
    url = urlsplit(response.json()["url"])
    assert (url.scheme, url.hostname, url.path) == (
        "https",
        "t.me",
        "/offline_test_bot",
    )
    code = parse_qs(url.query)["start"][0]
    assert 1 <= len(code) <= 64
    return code


async def test_create_stores_hash_and_expiry(client, sessions):
    assert (await client.get(BINDING)).json() == {"status": False}
    code = await create_code(client)
    async with sessions() as db:
        binding = await db.get(TelegramBinding, 1)
        assert binding.code_hash == hash_code(code) != code
        assert not binding.is_active and binding.chat_id is None
        remaining = await db.scalar(
            select(TelegramBinding.link_expires_at - func.now())
        )
        assert 0 < remaining.total_seconds() <= 301
    assert (await client.get(BINDING)).json() == {"status": False}


async def test_new_link_invalidates_old_one(client, sessions):
    old, new = await create_code(client), await create_code(client)
    assert old != new
    async with sessions() as db:
        service = TgService(db, app.state.telegram_bot, "offline_test_bot")
        assert not await service.confirm_binding("100", old)
        assert await service.confirm_binding("101", new)
        assert not await service.confirm_binding("102", new)
    async with sessions() as db:
        assert (await db.get(TelegramBinding, 1)).chat_id == "101"


async def test_expired_link_rejected(client, sessions):
    code = await create_code(client)
    async with sessions.begin() as db:
        await db.execute(update(TelegramBinding).values(link_expires_at=func.now()))
    async with sessions() as db:
        service = TgService(db, app.state.telegram_bot, "offline_test_bot")
        assert not await service.confirm_binding("101", code)
    assert (await client.get(BINDING)).json() == {"status": False}


async def test_activate_conflict_and_unbind(client, sessions):
    code = await create_code(client)
    async with sessions() as db:
        service = TgService(db, app.state.telegram_bot, "offline_test_bot")
        assert await service.confirm_binding("101", code)
    assert (await client.get(BINDING)).json() == {"status": True}
    assert (await client.post(BINDING)).status_code == 409
    for _ in range(2):
        response = await client.delete(BINDING)
        assert response.status_code == 204 and not response.content
    assert (await client.get(BINDING)).json() == {"status": False}
    async with sessions() as db:
        row = await db.get(TelegramBinding, 1)
        assert row.chat_id is None and row.code_hash is None and not row.is_active
    assert await create_code(client) != code


async def test_two_chats_only_one_wins(client, sessions):
    code = await create_code(client)
    barrier = asyncio.Barrier(2)

    async def claim(chat):
        async with sessions.begin() as db:
            await db.connection()
            await barrier.wait()
            return await TgRepository(db).confirm_binding(chat, hash_code(code))

    async with asyncio.timeout(10):
        results = await asyncio.gather(claim("111"), claim("222"))
    assert sorted(results) == [False, True]
    async with sessions() as db:
        row = await db.get(TelegramBinding, 1)
        assert row.chat_id == ("111" if results[0] else "222")


async def test_service_rolls_back_after_update_before_commit(
    client, sessions, monkeypatch
):
    code = await create_code(client)
    async with sessions() as db:
        service = TgService(db, app.state.telegram_bot, "offline_test_bot")
        confirm = service.repository.confirm_binding

        async def fail_after_update(**kwargs):
            assert await confirm(**kwargs)
            raise RuntimeError("failure before commit")

        monkeypatch.setattr(service.repository, "confirm_binding", fail_after_update)
        with pytest.raises(RuntimeError, match="before commit"):
            await service.confirm_binding("111", code)
        assert not db.in_transaction()
    async with sessions() as db:
        row = await db.get(TelegramBinding, 1)
        assert not row.is_active and row.chat_id is None
        assert row.code_hash == hash_code(code)
