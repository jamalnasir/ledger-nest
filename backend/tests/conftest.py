import os
from collections.abc import Iterator

# Settings are read at import time by the app, so set them before importing it.
# TEST_DATABASE_URL points the suite at MySQL (as CI does); the default is in-memory SQLite.
os.environ["DATABASE_URL"] = os.environ.get("TEST_DATABASE_URL", "sqlite+pysqlite:///:memory:")
os.environ.setdefault("SECRET_KEY", "test-only-secret-key-0123456789abcdef")
# The test client talks plain HTTP, which would not send a Secure cookie back.
os.environ["COOKIE_SECURE"] = "false"
os.environ["RATE_LIMIT_BACKEND"] = "memory"
os.environ["MAIL_BACKEND"] = "memory"

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, create_engine, event
from sqlalchemy.orm import Session
from sqlalchemy.pool import StaticPool

from app.core import mail
from app.core.db import get_session
from app.core.rate_limit import MemoryRateLimiter, get_rate_limiter
from app.main import app
from app.models import Base


@pytest.fixture(autouse=True)
def _empty_outbox() -> None:
    """Emails "sent" by one test must not be seen by the next."""
    mail.outbox.clear()


@pytest.fixture(autouse=True)
def _fresh_rate_limits() -> None:
    """Attempt counters must not carry over from one test to the next."""
    limiter = get_rate_limiter()
    assert isinstance(limiter, MemoryRateLimiter)
    limiter.clear()


@pytest.fixture
def engine() -> Iterator[Engine]:
    url = os.environ["DATABASE_URL"]
    if url.startswith("sqlite"):
        engine = create_engine(url, poolclass=StaticPool, connect_args={"check_same_thread": False})

        @event.listens_for(engine, "connect")
        def _enable_foreign_keys(dbapi_connection, _record):  # type: ignore[no-untyped-def]
            dbapi_connection.execute("PRAGMA foreign_keys=ON")
    else:
        engine = create_engine(url)

    Base.metadata.drop_all(engine)
    Base.metadata.create_all(engine)
    yield engine
    if url.startswith("sqlite"):
        # Each test gets its own in-memory database, which goes away with the engine.
        engine.dispose()
        return
    Base.metadata.drop_all(engine)
    engine.dispose()


@pytest.fixture
def session(engine: Engine) -> Iterator[Session]:
    with Session(engine, expire_on_commit=False) as session:
        yield session


@pytest.fixture
def client(engine: Engine) -> Iterator[TestClient]:
    """An API client whose requests use the test database."""

    def override() -> Iterator[Session]:
        with Session(engine, expire_on_commit=False) as session:
            yield session

    app.dependency_overrides[get_session] = override
    try:
        yield TestClient(app)
    finally:
        app.dependency_overrides.clear()
