from datetime import datetime

from sqlalchemy import JSON, BigInteger, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, BigId, IdMixin, TimestampMixin, UtcDateTime, utcnow


class User(IdMixin, TimestampMixin, Base):
    """A person who can sign in. Access to tenants is granted through memberships."""

    __tablename__ = "users"

    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str] = mapped_column(String(255))
    full_name: Mapped[str] = mapped_column(String(200))
    is_active: Mapped[bool] = mapped_column(default=True)
    # One of the people who run the service: may see every organisation's plan and
    # usage, never its books. Set only from the server's command line.
    is_platform_admin: Mapped[bool] = mapped_column(default=False)
    # When the person proved they receive mail at `email`, by opening a link sent there.
    email_verified_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    # Two-factor sign-in. The secret is encrypted; it is in use once `totp_enabled_at`
    # is set. `totp_last_step` is the time step of the last code taken, so that a code
    # works only once. The recovery codes are hashes.
    totp_secret: Mapped[str | None] = mapped_column(String(255))
    totp_enabled_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    totp_last_step: Mapped[int | None] = mapped_column(BigInteger)
    recovery_codes: Mapped[list[str] | None] = mapped_column(JSON)

    @property
    def email_verified(self) -> bool:
        return self.email_verified_at is not None

    @property
    def two_factor_enabled(self) -> bool:
        return self.totp_enabled_at is not None


class OneTimeToken(IdMixin, Base):
    """A link sent by email: to set a new password, or to confirm an email address.

    Only a hash is stored. A token works once and only until it expires.
    """

    __tablename__ = "auth_tokens"

    user_id: Mapped[int] = mapped_column(
        BigId, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    # "reset" or "verify".
    purpose: Mapped[str] = mapped_column(String(20))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime)
    used_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class RefreshToken(IdMixin, Base):
    """One refresh token. Only a hash is stored, never the token itself.

    Tokens are rotated: using one revokes it and issues the next in the same family.
    A revoked token that is presented again means the family may be stolen, so the
    whole family is revoked.
    """

    __tablename__ = "refresh_tokens"

    user_id: Mapped[int] = mapped_column(
        BigId, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    family_id: Mapped[str] = mapped_column(String(36), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)
    # Where the token was issued to, so a person can recognise their own sessions.
    ip_address: Mapped[str | None] = mapped_column(String(45))
    user_agent: Mapped[str | None] = mapped_column(String(255))
