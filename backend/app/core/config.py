from functools import lru_cache
from typing import Literal

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings, read from environment variables (and `.env` in development)."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    app_name: str = "LedgerNest"
    environment: str = "development"

    # Required: there is deliberately no default, so a missing value fails at start-up.
    database_url: str
    # Signs access tokens; HS256 needs at least 32 bytes.
    secret_key: SecretStr = Field(min_length=32)

    redis_url: str = "redis://localhost:6379/0"
    access_token_minutes: int = 15
    refresh_token_days: int = 14
    # The refresh cookie is sent over HTTPS only. Browsers also accept it on http://localhost.
    cookie_secure: bool = True
    # Where sign-in attempt counters are kept. "redis" is shared by all API processes;
    # "memory" is per process and meant for tests and single-process development.
    rate_limit_backend: Literal["redis", "memory"] = "redis"
    # Seeds demo accounts with a published password and shows them on the sign-in page.
    # Never turn this on for an installation that holds real data.
    demo_mode: bool = False


@lru_cache
def get_settings() -> Settings:
    return Settings()
