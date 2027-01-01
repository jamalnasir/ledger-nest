"""Links sent by email that work once: password reset and email confirmation."""

import logging
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.auth.models import OneTimeToken, User
from app.auth.tokens import hash_refresh_token, new_refresh_token
from app.core import mail
from app.core.config import get_settings
from app.core.db import utcnow

logger = logging.getLogger(__name__)

RESET = "reset"
VERIFY = "verify"
LIFETIMES = {RESET: timedelta(hours=1), VERIFY: timedelta(days=3)}


def issue(session: Session, user: User, purpose: str) -> str:
    """Creates a token for `user` and returns it. Earlier unused ones stop working."""
    now = utcnow()
    session.execute(
        update(OneTimeToken)
        .where(
            OneTimeToken.user_id == user.id,
            OneTimeToken.purpose == purpose,
            OneTimeToken.used_at.is_(None),
        )
        .values(used_at=now)
    )
    raw_token, token_hash = new_refresh_token()
    session.add(
        OneTimeToken(
            user_id=user.id,
            purpose=purpose,
            token_hash=token_hash,
            expires_at=now + LIFETIMES[purpose],
        )
    )
    return raw_token


def consume(session: Session, raw_token: str, purpose: str) -> User | None:
    """Uses up a token and returns its user, or None if it is unknown, used or expired."""
    token = session.scalar(
        select(OneTimeToken)
        .where(
            OneTimeToken.token_hash == hash_refresh_token(raw_token),
            OneTimeToken.purpose == purpose,
        )
        .with_for_update()
    )
    now = utcnow()
    if token is None or token.used_at is not None or token.expires_at <= now:
        return None
    token.used_at = now
    user = session.get(User, token.user_id)
    return user if user is not None and user.is_active else None


def send_quietly(email: mail.Email) -> None:
    """Sends an email whose failure must not change the response.

    Whether a password-reset email could be sent must not show whether the address has
    an account, and a sign-up must not fail because the mail queue is down.
    """
    try:
        mail.send(email)
    except Exception:
        logger.exception("Could not send email with subject %r", email.subject)


def reset_email(user: User, raw_token: str) -> mail.Email:
    app_name = get_settings().app_name
    address = mail.link(f"/reset-password?token={raw_token}")
    return mail.Email(
        to=user.email,
        subject=f"Set a new {app_name} password",
        body=(
            f"Hello {user.full_name},\n\n"
            f"Someone asked to set a new password for your {app_name} account. "
            "To choose one, open this link within an hour:\n\n"
            f"{address}\n\n"
            "If it was not you, ignore this email. Your password stays as it is.\n"
        ),
    )


def verify_email(user: User, raw_token: str) -> mail.Email:
    app_name = get_settings().app_name
    address = mail.link(f"/verify-email?token={raw_token}")
    return mail.Email(
        to=user.email,
        subject=f"Confirm your email address for {app_name}",
        body=(
            f"Hello {user.full_name},\n\n"
            f"To confirm that this is your email address, open this link:\n\n{address}\n\n"
            f"If you did not create a {app_name} account, ignore this email.\n"
        ),
    )
