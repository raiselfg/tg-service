import asyncio
import os

import secrets
import subprocess
import time
from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
import pytest
from aiogram.client.session.aiohttp import AiohttpSession
from aiogram.methods import GetMe, GetUpdates
from aiogram.types import BotFullInfo
from alembic.config import Config
from pydantic import SecretStr

from alembic import command
from app.config import Settings

# app.main selects routes at import time. Never load local credentials in tests.
with patch("app.config.get_settings", return_value=Settings.model_construct(app_env="dev")):
    import app.main


@pytest.fixture(scope="session")
def settings():
    # Bypass BaseSettings sources entirely: never load the developer's .env.
    return Settings.model_construct(
        app_env="dev",
        api_key=SecretStr("offline_internal_only"),
        pg_host="127.0.0.1",
        pg_port=1,
        pg_user="postgres",
        pg_password=SecretStr(secrets.token_urlsafe(24)),
        pg_db="telegram_template",
        telegram_bot_username="offline_test_bot",
        telegram_bot_token=SecretStr("123456:offline_test_only"),
        telegram_proxy_url=SecretStr("http://127.0.0.1:1"),
    )


@pytest.fixture(autouse=True)
def telegram(monkeypatch):
    # Keep aiogram filters, dispatch, method construction and session management real.
    transport = AsyncMock(side_effect=AssertionError("Unexpected Telegram API request"))

    async def request(self, bot, method, **kwargs):
        if isinstance(method, GetMe):
            return BotFullInfo.model_construct(
                id=123456, is_bot=True, first_name="Offline", username="offline_test_bot"
            )
        if isinstance(method, GetUpdates):
            await asyncio.Future()
        return await transport(bot, method, **kwargs)

    monkeypatch.setattr(AiohttpSession, "make_request", request)
    return transport


def docker(*args, **kwargs):
    return subprocess.run(
        ["docker", *args],
        check=True,
        stdout=subprocess.PIPE,
        text=True,
        timeout=45,
        **kwargs,
    ).stdout.strip()


@pytest.fixture(scope="session")
def postgres(settings):
    # Only a new disposable container; never connect to a user-provided database.
    container = docker(
        "run",
        "--detach",
        "--rm",
        "--tmpfs",
        "/var/lib/postgresql/data",
        "--publish",
        "127.0.0.1::5432",
        "--env",
        "POSTGRES_PASSWORD",
        "--env",
        f"POSTGRES_DB={settings.pg_db}",
        "postgres:17-alpine",
        env={
            **os.environ,
            "POSTGRES_PASSWORD": settings.pg_password.get_secret_value(),
        },
    )
    try:
        port = int(docker("port", container, "5432/tcp").rsplit(":", 1)[1])
        template = settings.model_copy(update={"pg_port": port})
        deadline = time.monotonic() + 30
        while True:
            try:
                docker(
                    "exec", container, "pg_isready", "-h", "127.0.0.1", "-U", "postgres"
                )
                break
            except subprocess.CalledProcessError:
                if time.monotonic() >= deadline:
                    pytest.fail("Test PostgreSQL not ready within 30 seconds")
                time.sleep(0.25)

        config = Config()
        config.set_main_option(
            "script_location", str(Path(__file__).resolve().parents[1] / "alembic")
        )
        with patch("app.config.get_settings", return_value=template):
            command.upgrade(config, "head")
        yield container, template
    finally:
        docker("stop", "--time", "5", container)


@pytest.fixture
def db_settings(postgres):
    container, template = postgres
    name = f"test_{uuid4().hex}"
    docker("exec", container, "createdb", "-U", "postgres", "-T", template.pg_db, name)
    return template.model_copy(update={"pg_db": name})


@pytest.fixture
async def client(db_settings, monkeypatch):
    from app.main import app

    monkeypatch.setattr("app.lifespan.get_settings", lambda: db_settings)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(
            transport=transport, base_url="http://test",
            headers={"X-API-Key": db_settings.api_key.get_secret_value()},
        ) as http:
            yield http


@pytest.fixture
def sessions(client):
    from app.main import app

    return app.state.session_factory


@pytest.fixture
def update():
    def build(text, *, chat_id=101, kind="private", update_id=1):
        return {
            "update_id": update_id,
            "message": {
                "message_id": update_id,
                "date": 1700000000,
                "from": {"id": 101, "first_name": "Offline", "is_bot": False},
                "chat": {"id": chat_id, "type": kind},
                "text": text,
            },
        }

    return build
