from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", hide_input_in_errors=True)

    app_env: Literal["dev", "prod"]

    pg_user: str
    pg_password: SecretStr
    pg_db: str
    pg_port: int = Field(ge=1, le=65535)
    pg_host: str

    telegram_bot_token: SecretStr
    telegram_bot_username: str
    telegram_proxy_url: SecretStr
    telegram_webhook_url: str
    telegram_webhook_secret: SecretStr
    api_key: SecretStr

    @field_validator("*", mode="before")
    @classmethod
    def reject_missing_value(cls, value: object) -> object:
        if isinstance(value, str) and not value.strip():
            raise ValueError("Value must not be empty")
        return value

    @property
    def database_url(self) -> URL:
        return URL.create(
            "postgresql+asyncpg",
            username=self.pg_user,
            password=self.pg_password.get_secret_value(),
            host=self.pg_host,
            port=self.pg_port,
            database=self.pg_db,
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()  # pyright: ignore[reportCallIssue]