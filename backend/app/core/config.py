from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings, read from environment variables (and `.env` in development)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "LedgerNest"
    environment: str = "development"

    # Required: there is deliberately no default, so a missing value fails at start-up.
    database_url: str
    secret_key: SecretStr

    redis_url: str = "redis://localhost:6379/0"
    access_token_minutes: int = 15
    refresh_token_days: int = 14


@lru_cache
def get_settings() -> Settings:
    return Settings()
