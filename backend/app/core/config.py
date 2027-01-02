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

    # How emails leave the application:
    #   "log"    writes them to the server log instead of sending. For development only:
    #            the log then holds password-reset links.
    #   "smtp"   hands them to the worker, which sends them through SMTP_HOST.
    #   "memory" keeps them in the process, for tests.
    mail_backend: Literal["log", "smtp", "memory"] = "log"
    smtp_host: str = ""
    smtp_port: int = 587
    smtp_username: str = ""
    smtp_password: SecretStr = SecretStr("")
    # "starttls" upgrades a plain connection (port 587), "ssl" connects encrypted (465).
    smtp_security: Literal["starttls", "ssl", "none"] = "starttls"
    mail_from: str = "LedgerNest <no-reply@localhost>"
    # The address people open the app at; links in emails start with it.
    app_url: str = "http://localhost:8080"

    # Lets a monitoring system read request counters at /api/metrics, with this value as
    # its bearer token. Empty: the address does not exist.
    metrics_token: SecretStr = SecretStr("")
    # Offers the test payment provider, which takes no money. It is always offered
    # outside production; switch it on in production only to try the flow.
    payment_test_provider: bool = False

    # AI features are off unless a provider is named here, and then only for the
    # companies whose admin has allowed them. They send what they read (a bill, line
    # descriptions, bank lines, account names) to that provider.
    # A company's admin can connect a provider with the company's own key, in the app.
    # What is set here is the server's own provider, used by companies that have none:
    #   "none"       no provider of the server's.
    #   "anthropic"  Claude; the key is read from ANTHROPIC_API_KEY.
    #   "openai", "gemini", "deepseek"   the key is AI_API_KEY, and AI_MODEL must be set.
    #   "fake"       a stand-in that calls nobody, for tests and for trying the screens.
    ai_provider: Literal["none", "anthropic", "openai", "gemini", "deepseek", "fake"] = "none"
    # Empty: Claude's default model. The other providers have no default.
    ai_model: str = ""
    ai_api_key: SecretStr = SecretStr("")
    # The largest document that is sent to be read.
    ai_max_document_mb: int = 8


@lru_cache
def get_settings() -> Settings:
    return Settings()
