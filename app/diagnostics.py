import json
import logging
import os
from collections.abc import Awaitable, Callable
from contextvars import ContextVar
from datetime import UTC, datetime
from time import monotonic
from typing import Any

from aiogram import Bot, loggers
from aiogram.client.session.middlewares.base import NextRequestMiddlewareType
from aiogram.dispatcher.event.bases import UNHANDLED
from aiogram.exceptions import TelegramConflictError
from aiogram.methods import GetMe, GetUpdates, TelegramMethod
from aiogram.types import TelegramObject, Update

logger = logging.getLogger("tg-service")
update_id = ContextVar[int | None]("update_id", default=None)


def _safe_aiogram_log(record: logging.LogRecord) -> bool:
    # These duplicate our structured errors, but include raw exception text and SQL.
    return not str(record.msg).startswith((
        "Failed to fetch updates", "Cause exception while process update",
    ))


def configure_logging() -> None:
    logging.basicConfig(format="%(message)s")
    logger.setLevel(logging.INFO)
    for source in (loggers.dispatcher, loggers.event):
        source.addFilter(_safe_aiogram_log)


def log(event: str, *, level: int = logging.INFO, **fields: object) -> None:
    if update_id.get() is not None:
        fields["update_id"] = update_id.get()
    logger.log(level, json.dumps({
        "timestamp": datetime.now(UTC).isoformat(timespec="milliseconds"),
        "level": logging.getLevelName(level), "pid": os.getpid(), "event": event, **fields,
    }))


def error_fields(exc: Exception) -> dict[str, str]:
    fields = {"error": type(exc).__name__}
    cause = getattr(exc, "original", None) or exc.__cause__ or exc.__context__
    if cause is not None:
        fields["cause"] = type(cause).__name__
    if isinstance(exc, TelegramConflictError):
        message = exc.message.lower()
        if "webhook" in message:
            fields["reason"] = "active_webhook"
        elif "other getupdates" in message:
            fields["reason"] = "another_poller"
    return fields


class TelegramRequests:
    def __init__(self, username: str) -> None:
        self.username = username
        self.last_heartbeat: float | None = None
        self.failures = 0

    async def __call__(
        self,
        make_request: NextRequestMiddlewareType[Any],
        bot: Bot,
        method: TelegramMethod[Any],
    ) -> Any:
        polling = isinstance(method, GetUpdates)
        name = method.__api_method__
        if not polling or self.last_heartbeat is None:
            log("telegram.request", method=name)
        start = monotonic()
        try:
            # BaseSession passes the decoded result, not the Response envelope.
            result: Any = await make_request(bot, method)
        except Exception as exc:
            if polling:
                self.failures += 1
            log("telegram.failed", level=logging.ERROR, method=name,
                duration_ms=round((monotonic() - start) * 1000), **error_fields(exc))
            raise

        now = monotonic()
        duration = round((now - start) * 1000)
        if polling:
            if self.failures:
                log("polling.recovered", failed_attempts=self.failures)
                self.failures = 0
            if self.last_heartbeat is None or now - self.last_heartbeat >= 60:
                self.last_heartbeat = now
                log("polling.heartbeat", duration_ms=duration, updates=len(result))
        elif isinstance(method, GetMe):
            matches = (result.username or "").lower() == self.username.lower()
            log("telegram.identity", level=logging.INFO if matches else logging.WARNING,
                username=result.username, username_matches=matches, duration_ms=duration)
        else:
            log("telegram.ok", method=name, duration_ms=duration)
        return result


async def trace_update(
    handler: Callable[[TelegramObject, dict[str, Any]], Awaitable[Any]],
    event: TelegramObject,
    data: dict[str, Any],
) -> Any:
    if not isinstance(event, Update):
        return await handler(event, data)
    token = update_id.set(event.update_id)
    start = monotonic()
    try:
        message = event.message
        log("update.received", chat_type=message.chat.type if message else None)
        result = await handler(event, data)
        log("update.ignored" if result is UNHANDLED else "update.handled",
            duration_ms=round((monotonic() - start) * 1000))
        return result
    except Exception as exc:
        log("update.failed", level=logging.ERROR, **error_fields(exc))
        raise
    finally:
        update_id.reset(token)
