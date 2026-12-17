import runpy
import sys

import pytest
from aiogram.exceptions import TelegramBadRequest
from aiogram.methods import GetWebhookInfo, SetWebhook
from aiogram.types import WebhookInfo


@pytest.fixture
def cli(monkeypatch, settings):
    monkeypatch.setattr("app.config.get_settings", lambda: settings)

    def run(*args):
        monkeypatch.setattr(sys, "argv", ["webhook", *args])
        runpy.run_module("app.cli.webhook", run_name="__main__")

    return run


@pytest.mark.parametrize(("arg", "exit_code"), [("--help", 0), ("invalid", 2)])
def test_argument_parsing(cli, telegram, arg, exit_code):
    with pytest.raises(SystemExit) as error:
        cli(arg)
    assert error.value.code == exit_code
    telegram.assert_not_awaited()


def test_set_registration_contract(cli, telegram, settings, capsys):
    telegram.side_effect = None
    telegram.return_value = True
    cli("set")
    telegram.assert_awaited_once()
    call = telegram.await_args
    method = call.args[1]
    assert isinstance(method, SetWebhook)
    assert method.url == str(settings.telegram_webhook_url)
    assert method.allowed_updates == ["message"]
    assert method.drop_pending_updates is False
    assert method.max_connections == 10 and call.kwargs["timeout"] == 10
    assert method.secret_token == settings.telegram_webhook_secret.get_secret_value()
    output = capsys.readouterr()
    assert output.out.strip()
    for secret in (settings.telegram_webhook_secret, settings.telegram_bot_token):
        assert secret.get_secret_value() not in output.out + output.err


@pytest.mark.parametrize("configured", [True, False])
def test_info(cli, telegram, configured, settings, capsys):
    telegram.side_effect = None
    telegram.return_value = WebhookInfo(
        url=str(settings.telegram_webhook_url) if configured else "",
        has_custom_certificate=False,
        pending_update_count=17,
        max_connections=10,
        allowed_updates=["message"],
        last_error_message="test delivery failure",
    )
    cli("info")
    telegram.assert_awaited_once()
    assert isinstance(telegram.await_args.args[1], GetWebhookInfo)
    out = capsys.readouterr().out
    if configured:
        assert str(settings.telegram_webhook_url) in out
        assert "17" in out and "test delivery failure" in out and "message" in out
    else:
        assert "not configured" in out.lower()


@pytest.mark.parametrize(
    ("action", "failure", "message"),
    [
        ("set", False, "registration failed"),
        ("set", TimeoutError(), "timed out"),
        (
            "info",
            TelegramBadRequest(method=GetWebhookInfo(), message="offline failure"),
            "offline failure",
        ),
    ],
)
def test_failure_exits_without_success(cli, telegram, capsys, action, failure, message):
    telegram.side_effect = [failure]
    with pytest.raises(SystemExit) as error:
        cli(action)
    assert message in str(error.value.code)
    assert not capsys.readouterr().out
    telegram.assert_awaited_once()
