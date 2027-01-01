"""Attempt counters for rate limiting.

A counter is a fixed window: it starts at the first hit and disappears `window_seconds`
later. Counters live in Redis so every API process sees the same numbers. If Redis cannot
be reached, counting continues in this process's memory instead of being switched off.
"""

import logging
import threading
import time
from collections.abc import Callable
from functools import lru_cache
from typing import Annotated, Protocol

import redis
from fastapi import Depends

from app.core.config import get_settings

logger = logging.getLogger(__name__)

_PREFIX = "ledgernest:ratelimit:"


class RateLimiter(Protocol):
    def hit(self, key: str, window_seconds: int) -> int:
        """Adds one to the counter and returns the new count."""

    def count(self, key: str) -> int:
        """The current count, without changing it."""

    def retry_after(self, key: str) -> int:
        """Seconds until the counter disappears (at least 1)."""

    def reset(self, key: str) -> None: ...


class MemoryRateLimiter:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        # key -> (count, time the window ends)
        self._counters: dict[str, tuple[int, float]] = {}

    def _live(self, key: str) -> tuple[int, float] | None:
        entry = self._counters.get(key)
        if entry is not None and entry[1] <= self._clock():
            del self._counters[key]
            return None
        return entry

    def hit(self, key: str, window_seconds: int) -> int:
        with self._lock:
            entry = self._live(key)
            count, ends_at = entry if entry else (0, self._clock() + window_seconds)
            self._counters[key] = (count + 1, ends_at)
            return count + 1

    def count(self, key: str) -> int:
        with self._lock:
            entry = self._live(key)
            return entry[0] if entry else 0

    def retry_after(self, key: str) -> int:
        with self._lock:
            entry = self._live(key)
            return max(1, round(entry[1] - self._clock())) if entry else 1

    def reset(self, key: str) -> None:
        with self._lock:
            self._counters.pop(key, None)

    def clear(self) -> None:
        with self._lock:
            self._counters.clear()


class RedisRateLimiter:
    def __init__(self, client: redis.Redis) -> None:
        self._redis = client

    def hit(self, key: str, window_seconds: int) -> int:
        pipeline = self._redis.pipeline()
        pipeline.incr(_PREFIX + key)
        # NX: only the first hit starts the window; later hits do not extend it.
        pipeline.expire(_PREFIX + key, window_seconds, nx=True)
        count, _ = pipeline.execute()
        return int(count)

    def count(self, key: str) -> int:
        value = self._redis.get(_PREFIX + key)
        return int(value) if value else 0

    def retry_after(self, key: str) -> int:
        return max(1, int(self._redis.ttl(_PREFIX + key)))

    def reset(self, key: str) -> None:
        self._redis.delete(_PREFIX + key)


class FallbackRateLimiter:
    """Uses `primary`; if Redis fails, keeps limiting with `fallback` instead of not at all.

    After a failure Redis is left alone for a short while, so that an outage does not add
    a connection timeout to every sign-in.
    """

    RETRY_PRIMARY_AFTER_SECONDS = 30.0

    def __init__(
        self,
        primary: RateLimiter,
        fallback: RateLimiter,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._primary = primary
        self._fallback = fallback
        self._clock = clock
        self._primary_down_until = 0.0

    def _call[T](self, name: str, use: Callable[[RateLimiter], T]) -> T:
        if self._clock() < self._primary_down_until:
            return use(self._fallback)
        try:
            return use(self._primary)
        except redis.RedisError:
            logger.warning("Rate limiter: Redis unavailable during %s; counting in memory.", name)
            self._primary_down_until = self._clock() + self.RETRY_PRIMARY_AFTER_SECONDS
            return use(self._fallback)

    def hit(self, key: str, window_seconds: int) -> int:
        return self._call("hit", lambda limiter: limiter.hit(key, window_seconds))

    def count(self, key: str) -> int:
        return self._call("count", lambda limiter: limiter.count(key))

    def retry_after(self, key: str) -> int:
        return self._call("retry_after", lambda limiter: limiter.retry_after(key))

    def reset(self, key: str) -> None:
        self._call("reset", lambda limiter: limiter.reset(key))


@lru_cache
def get_rate_limiter() -> RateLimiter:
    settings = get_settings()
    if settings.rate_limit_backend == "memory":
        return MemoryRateLimiter()
    client = redis.Redis.from_url(
        settings.redis_url,
        decode_responses=True,
        # Short timeouts: a slow Redis must not make sign-in hang.
        socket_connect_timeout=0.5,
        socket_timeout=0.5,
    )
    return FallbackRateLimiter(RedisRateLimiter(client), MemoryRateLimiter())


RateLimiterDep = Annotated[RateLimiter, Depends(get_rate_limiter)]
