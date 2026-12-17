from unittest.mock import AsyncMock, Mock

import pytest
from aiogram import Dispatcher
from aiogram.client.session.aiohttp import AiohttpSession

from app.main import app
from app.telegram import create_bot, create_bot_router


def test_router_is_fresh_per_dispatcher():
    a, b = create_bot_router(), create_bot_router()
    assert a is not b
    first, second = Dispatcher(), Dispatcher()
    first.include_router(a)
    second.include_router(b)
    assert a.parent_router is first and b.parent_router is second
    assert len(a.message.handlers) == len(b.message.handlers) == 1


@pytest.fixture
def database(monkeypatch, settings):
    db = Mock()
    db.engine.dispose = AsyncMock()
    monkeypatch.setattr("app.lifespan.get_settings", lambda: settings)
    monkeypatch.setattr("app.lifespan.create_database", lambda _: db)
    return db


async def test_lifespan_restarts_without_duplicate_handlers(
    database, settings, telegram
):
    dispatchers = []
    for iteration in (1, 2):
        async with app.router.lifespan_context(app):
            assert app.state.settings is settings
            assert app.state.session_factory is database.session_factory
            dispatcher = app.state.dispatcher
            assert dispatcher not in dispatchers
            dispatchers.append(dispatcher)
            assert dispatcher.resolve_used_update_types() == ["message"]
            session = await app.state.telegram_bot.session.create_session()
            assert not session.closed
        assert session.closed
        assert database.engine.dispose.await_count == iteration
    telegram.assert_not_awaited()


async def test_startup_failure_disposes_engine(database, monkeypatch):
    def fail():
        raise RuntimeError("startup failure")

    monkeypatch.setattr("app.lifespan.create_bot_router", fail)
    with pytest.raises(RuntimeError, match="startup failure"):
        async with app.router.lifespan_context(app):
            pytest.fail("startup must not succeed")
    database.engine.dispose.assert_awaited_once()


async def test_shutdown_after_exception(database):
    session = None
    with pytest.raises(RuntimeError, match="shutdown test"):
        async with app.router.lifespan_context(app):
            session = await app.state.telegram_bot.session.create_session()
            raise RuntimeError("shutdown test")
    assert session is not None and session.closed
    database.engine.dispose.assert_awaited_once()


async def test_create_bot_closes_session_on_timeout(settings):
    session = None
    with pytest.raises(TimeoutError):
        async with create_bot(settings) as bot:
            assert isinstance(bot.session, AiohttpSession)
            session = await bot.session.create_session()
            assert not session.closed
            raise TimeoutError()
    assert session is not None and session.closed
