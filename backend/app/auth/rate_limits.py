"""Limits on sign-in and sign-up attempts.

Sign-in has three counters, so that neither one address nor many can guess passwords:

* every attempt from one IP address (stops one client hammering the endpoint);
* failed attempts for one email from one IP address (stops guessing one account, without
  letting a stranger lock the real owner out from elsewhere);
* failed attempts for one email from anywhere (stops guessing spread over many addresses).

Blocked attempts are refused before the password is checked, so they cost almost nothing.
"""

import hashlib
import math
from dataclasses import dataclass

from fastapi import HTTPException, status

from app.core.rate_limit import RateLimiter


@dataclass(frozen=True)
class Limit:
    attempts: int
    window_seconds: int


LOGIN_PER_IP = Limit(attempts=30, window_seconds=5 * 60)
LOGIN_FAILURES_PER_EMAIL_AND_IP = Limit(attempts=5, window_seconds=15 * 60)
LOGIN_FAILURES_PER_EMAIL = Limit(attempts=20, window_seconds=60 * 60)
REGISTER_PER_IP = Limit(attempts=10, window_seconds=60 * 60)
# Emails the application sends on request: password reset and email confirmation links.
EMAIL_LINKS_PER_IP = Limit(attempts=10, window_seconds=60 * 60)
EMAIL_LINKS_PER_EMAIL = Limit(attempts=3, window_seconds=60 * 60)


def _email_id(email: str) -> str:
    # Hashed so that email addresses are not stored in Redis key names.
    return hashlib.sha256(email.lower().encode()).hexdigest()[:32]


def _ip_key(action: str, ip: str | None) -> str:
    return f"{action}:ip:{ip or 'unknown'}"


def _failure_keys(ip: str | None, email: str) -> tuple[str, str]:
    email_id = _email_id(email)
    return f"login-fail:email-ip:{email_id}:{ip or 'unknown'}", f"login-fail:email:{email_id}"


def _too_many(limiter: RateLimiter, key: str) -> HTTPException:
    seconds = limiter.retry_after(key)
    minutes = math.ceil(seconds / 60)
    return HTTPException(
        status.HTTP_429_TOO_MANY_REQUESTS,
        f"Too many attempts. Try again in {minutes} minute{'' if minutes == 1 else 's'}.",
        headers={"Retry-After": str(seconds)},
    )


def _count_request(limiter: RateLimiter, key: str, limit: Limit) -> None:
    if limiter.hit(key, limit.window_seconds) > limit.attempts:
        raise _too_many(limiter, key)


def check_register_allowed(limiter: RateLimiter, ip: str | None) -> None:
    _count_request(limiter, _ip_key("register", ip), REGISTER_PER_IP)


def check_email_link_allowed(limiter: RateLimiter, ip: str | None, email: str) -> None:
    """Limits how many links one address can ask for, and how many one mailbox can be sent."""
    _count_request(limiter, _ip_key("email-link", ip), EMAIL_LINKS_PER_IP)
    _count_request(limiter, f"email-link:email:{_email_id(email)}", EMAIL_LINKS_PER_EMAIL)


def check_login_allowed(limiter: RateLimiter, ip: str | None, email: str) -> None:
    """Call before checking the password. Raises 429 if this attempt must be refused."""
    _count_request(limiter, _ip_key("login", ip), LOGIN_PER_IP)
    per_email_and_ip, per_email = _failure_keys(ip, email)
    if limiter.count(per_email_and_ip) >= LOGIN_FAILURES_PER_EMAIL_AND_IP.attempts:
        raise _too_many(limiter, per_email_and_ip)
    if limiter.count(per_email) >= LOGIN_FAILURES_PER_EMAIL.attempts:
        raise _too_many(limiter, per_email)


def record_login_failure(limiter: RateLimiter, ip: str | None, email: str) -> None:
    per_email_and_ip, per_email = _failure_keys(ip, email)
    limiter.hit(per_email_and_ip, LOGIN_FAILURES_PER_EMAIL_AND_IP.window_seconds)
    limiter.hit(per_email, LOGIN_FAILURES_PER_EMAIL.window_seconds)


def record_login_success(limiter: RateLimiter, ip: str | None, email: str) -> None:
    # Only this address's counter is cleared. The all-addresses counter runs out by itself,
    # so one success cannot wipe the record of guessing from elsewhere.
    per_email_and_ip, _ = _failure_keys(ip, email)
    limiter.reset(per_email_and_ip)
