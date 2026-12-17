import pytest
from pydantic import ValidationError

from app.config import Settings

REQUIRED = {key.upper() for key, field in Settings.model_fields.items() if field.is_required()}


@pytest.fixture
def valid_env(monkeypatch, settings):
    for key in REQUIRED:
        monkeypatch.delenv(key.lower(), raising=False)
        value = getattr(settings, key.lower())
        if hasattr(value, "get_secret_value"):
            value = value.get_secret_value()
        monkeypatch.setenv(key, str(value))
    monkeypatch.setenv("APP_ENV", "prod")


def test_valid_environment(valid_env):
    settings = Settings(_env_file=None)  # pyright: ignore[reportCallIssue]
    assert settings.app_env == "prod"


@pytest.mark.parametrize("name", sorted(REQUIRED))
@pytest.mark.parametrize("value", [None, "", "  "])
def test_missing_or_blank_variable(valid_env, monkeypatch, name, value):
    if value is None:
        monkeypatch.delenv(name)
    else:
        monkeypatch.setenv(name, value)
    with pytest.raises(ValidationError) as exc:
        Settings(_env_file=None)  # pyright: ignore[reportCallIssue]
    assert [error["loc"] for error in exc.value.errors()] == [(name.lower(),)]


@pytest.mark.parametrize("port", ["not-a-number", "0", "65536"])
def test_invalid_port(valid_env, monkeypatch, port):
    monkeypatch.setenv("PG_PORT", port)
    with pytest.raises(ValidationError, match="pg_port"):
        Settings(_env_file=None)  # pyright: ignore[reportCallIssue]
