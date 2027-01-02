from datetime import datetime
from typing import Any

from sqlalchemy import JSON, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, BigId, IdMixin, TimestampMixin, UtcDateTime, utcnow_seconds
from app.tenancy.scoping import CompanyScoped, company_table_args


class AiRun(IdMixin, CompanyScoped, Base):
    """One question put to an AI model, and what came back.

    Every call is recorded, whether it worked or not: who asked, what kind of thing was
    asked, which model answered and what it proposed. A document that was read is kept
    only as its name and a hash, not its contents.
    """

    __tablename__ = "ai_runs"
    __table_args__ = company_table_args(
        Index("ix_ai_runs_tenant_id_created_at", "tenant_id", "created_at"),
    )

    # read_document, suggest_accounts or suggest_bank_match.
    task: Mapped[str] = mapped_column(String(40))
    # ok, refused or failed.
    status: Mapped[str] = mapped_column(String(20))
    provider: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(100))
    user_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("users.id"))
    # What it was about, for the list: a file name, a statement line's description.
    subject: Mapped[str | None] = mapped_column(String(255))
    # SHA-256 of a document that was read.
    input_hash: Mapped[str | None] = mapped_column(String(64))
    # What the model proposed, as it came back, before the application checked it.
    output: Mapped[dict[str, Any] | None] = mapped_column(JSON)
    error: Mapped[str | None] = mapped_column(String(500))
    input_tokens: Mapped[int] = mapped_column(default=0)
    output_tokens: Mapped[int] = mapped_column(default=0)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow_seconds)


class AiConnection(IdMixin, CompanyScoped, TimestampMixin, Base):
    """The AI provider a company has connected, with its own key.

    The key is stored encrypted and is never sent back to anyone: the application only
    says whether one is set.
    """

    __tablename__ = "ai_connections"
    __table_args__ = company_table_args(UniqueConstraint("tenant_id", "company_id"))

    # anthropic, openai, gemini or deepseek.
    provider: Mapped[str] = mapped_column(String(40))
    model: Mapped[str] = mapped_column(String(100))
    api_key_encrypted: Mapped[str] = mapped_column(String(1000))
    # The last characters of the key, to tell which one is in use.
    api_key_hint: Mapped[str] = mapped_column(String(8))
    updated_by_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("users.id"))
