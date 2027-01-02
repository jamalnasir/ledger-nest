"""Revaluation: bringing what is owed in foreign currencies to the rate of the day."""

import enum
from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, Date, ForeignKey, ForeignKeyConstraint, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, BigId, IdMixin, Money, UtcDateTime, str_enum, utcnow_seconds
from app.tenancy.scoping import CompanyScoped, company_table_args


class RevaluationStatus(enum.StrEnum):
    POSTED = "posted"
    VOID = "void"


class Revaluation(IdMixin, CompanyScoped, Base):
    """Open foreign receivables and payables restated at the rates of one day.

    The gain or loss is not realised: it is posted on that day and taken back the next,
    so the documents keep the rates they were booked at and settle as before.
    """

    __tablename__ = "revaluations"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "company_id", "number"),
        ForeignKeyConstraint(
            ["tenant_id", "journal_entry_id"],
            ["journal_entries.tenant_id", "journal_entries.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "reversal_entry_id"],
            ["journal_entries.tenant_id", "journal_entries.id"],
            ondelete="RESTRICT",
        ),
    )

    number: Mapped[int] = mapped_column(BigId)
    status: Mapped[RevaluationStatus] = mapped_column(
        str_enum(RevaluationStatus), default=RevaluationStatus.POSTED
    )
    as_of: Mapped[date] = mapped_column(Date)
    # Currency code to the rate used, as text.
    rates: Mapped[dict[str, Any]] = mapped_column(JSON)
    # The gain (positive) or loss (negative) in the company's currency.
    result: Mapped[Money]
    journal_entry_id: Mapped[int | None] = mapped_column(BigId)
    reversal_entry_id: Mapped[int | None] = mapped_column(BigId)
    created_by_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow_seconds)
    voided_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
