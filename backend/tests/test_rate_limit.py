import os

import pytest
import redis
from fastapi.testclient import TestClient

from app.auth import rate_limits
from app.auth.rate_limits import Limit
from app.core.rate_limit import (
    FallbackRateLimiter,
    MemoryRateLimiter,
    RateLimiter,
    RedisRateLimiter,
)
from tests.helpers import PASSWORD, register

LOGIN = "/api/v1/auth/login"


def _login(client: TestClient, email: str, password: str = "wrong password") -> int:
    return client.post(LOGIN, json={"email": email, "password": password}).status_code


def test_repeated_wrong_passwords_lock_the_email_for_that_address(client: TestClient) -> None:
    account = register(client, "ada@example.com")
    assert [_login(client, account.email) for _ in range(5)] == [401] * 5

    blocked = client.post(LOGIN, json={"email": account.email, "password": PASSWORD})
    assert blocked.status_code == 429  # even the right password is refused now
    assert 0 < int(blocked.headers["retry-after"]) <= 15 * 60
    assert blocked.json()["detail"] == "Too many attempts. Try again in 15 minutes."
    assert "set-cookie" not in blocked.headers


def test_a_lock_on_one_email_does_not_block_others(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    bob = register(client, "bob@example.com", "Bob Co")
    for _ in range(5):
        _login(client, ada.email)

    assert _login(client, ada.email, PASSWORD) == 429
    assert _login(client, bob.email, PASSWORD) == 200


def test_unknown_emails_are_limited_the_same_way(client: TestClient) -> None:
    """Otherwise the 429 itself would reveal which emails have accounts."""
    assert [_login(client, "nobody@example.com") for _ in range(6)] == [401] * 5 + [429]


def test_a_successful_sign_in_clears_the_failures(client: TestClient) -> None:
    account = register(client, "ada@example.com")
    for _ in range(4):
        _login(client, account.email)
    assert _login(client, account.email, PASSWORD) == 200
    assert [_login(client, account.email) for _ in range(4)] == [401] * 4
    assert _login(client, account.email, PASSWORD) == 200


def test_guessing_one_email_from_many_addresses_is_stopped(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(rate_limits, "LOGIN_FAILURES_PER_EMAIL", Limit(3, 3600))
    account = register(client, "ada@example.com")
    limiter = _limiter()
    for address in ("10.0.0.1", "10.0.0.2", "10.0.0.3"):
        rate_limits.record_login_failure(limiter, address, account.email)

    # A fourth address has no failures of its own, but the email is locked everywhere.
    assert _login(client, account.email, PASSWORD) == 429


def test_one_address_cannot_hammer_sign_in(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(rate_limits, "LOGIN_PER_IP", Limit(3, 300))
    statuses = [_login(client, f"user{n}@example.com") for n in range(5)]
    assert statuses == [401, 401, 401, 429, 429]


def test_sign_up_is_limited_per_address(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(rate_limits, "REGISTER_PER_IP", Limit(2, 3600))
    register(client, "one@example.com")
    register(client, "two@example.com")
    third = client.post(
        "/api/v1/auth/register",
        json={
            "email": "three@example.com",
            "password": PASSWORD,
            "full_name": "Three",
            "organisation_name": "Three Co",
        },
    )
    assert third.status_code == 429
    assert third.json()["detail"] == "Too many attempts. Try again in 60 minutes."


def _limiter() -> RateLimiter:
    from app.core.rate_limit import get_rate_limiter

    return get_rate_limiter()


# --- The counters themselves ----------------------------------------------------------


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def test_memory_counter_window() -> None:
    clock = _Clock()
    limiter = MemoryRateLimiter(clock)

    assert [limiter.hit("k", 60), limiter.hit("k", 60)] == [1, 2]
    clock.now += 45
    assert limiter.count("k") == 2
    assert limiter.retry_after("k") == 15
    # A later hit does not extend the window.
    assert limiter.hit("k", 60) == 3
    clock.now += 15
    assert limiter.count("k") == 0
    assert limiter.hit("k", 60) == 1

    limiter.reset("k")
    assert limiter.count("k") == 0
    assert limiter.retry_after("k") == 1


class _FlakyRedis(MemoryRateLimiter):
    def __init__(self) -> None:
        super().__init__()
        self.down = True
        self.calls = 0

    def hit(self, key: str, window_seconds: int) -> int:
        self.calls += 1
        if self.down:
            raise redis.ConnectionError("down")
        return super().hit(key, window_seconds)


def test_limiting_continues_in_memory_when_redis_is_down() -> None:
    clock = _Clock()
    flaky = _FlakyRedis()
    limiter = FallbackRateLimiter(flaky, MemoryRateLimiter(), clock)

    assert [limiter.hit("k", 60), limiter.hit("k", 60), limiter.hit("k", 60)] == [1, 2, 3]
    # Redis was tried once, then left alone instead of timing out on every request.
    assert flaky.calls == 1

    flaky.down = False
    clock.now += FallbackRateLimiter.RETRY_PRIMARY_AFTER_SECONDS + 1
    assert limiter.hit("other", 60) == 1
    assert flaky.calls == 2


@pytest.mark.skipif("TEST_REDIS_URL" not in os.environ, reason="needs TEST_REDIS_URL")
def test_redis_counter_window() -> None:
    client = redis.Redis.from_url(os.environ["TEST_REDIS_URL"], decode_responses=True)
    limiter = RedisRateLimiter(client)
    key = f"test:{os.urandom(6).hex()}"
    try:
        assert limiter.count(key) == 0
        assert [limiter.hit(key, 60), limiter.hit(key, 60), limiter.hit(key, 60)] == [1, 2, 3]
        assert limiter.count(key) == 3
        assert 55 <= limiter.retry_after(key) <= 60
        limiter.reset(key)
        assert limiter.count(key) == 0
        assert limiter.retry_after(key) == 1
    finally:
        limiter.reset(key)
