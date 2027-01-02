"""Revenue recognition: income invoiced now and earned over the months that follow."""

import enum
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    ForeignKeyConstraint,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import (
    Base,
    BigId,
    IdMixin,
    Money,
    TimestampMixin,
    UtcDateTime,
    str_enum,
    utcnow_seconds,
)
from app.tenancy.scoping import CompanyScoped, company_table_args


def _key(column: str, table: str, ondelete: str = "RESTRICT") -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["tenant_id", column], [f"{table}.tenant_id", f"{table}.id"], ondelete=ondelete
    )


class ScheduleStatus(enum.StrEnum):
    ACTIVE = "active"
    DONE = "done"  # all of it has been recognised
    CANCELLED = "cancelled"


class RevenueSchedule(IdMixin, CompanyScoped, TimestampMixin, Base):
    """Part of an invoice's income held back as a liability and released month by month.

    Making a schedule moves the amount from the income account to deferred revenue on
    the invoice date. Each month's share then moves back as it is earned.
    """

    __tablename__ = "revenue_schedules"
    __table_args__ = company_table_args(
        _key("invoice_id", "invoices"),
        _key("income_account_id", "accounts"),
        _key("deferred_account_id", "accounts"),
        _key("deferral_entry_id", "journal_entries"),
        CheckConstraint("amount > 0", name="amount_is_positive"),
    )

    invoice_id: Mapped[int] = mapped_column(BigId)
    description: Mapped[str] = mapped_column(String(255))
    # In the company's currency.
    amount: Mapped[Money]
    income_account_id: Mapped[int] = mapped_column(BigId)
    deferred_account_id: Mapped[int] = mapped_column(BigId)
    # Earned in equal parts over this many months, from the month of this day.
    start_date: Mapped[date] = mapped_column(Date)
    months: Mapped[int]
    status: Mapped[ScheduleStatus] = mapped_column(
        str_enum(ScheduleStatus), default=ScheduleStatus.ACTIVE
    )
    recognised: Mapped[Money] = mapped_column(default=Decimal(0))
    recognised_through: Mapped[date | None] = mapped_column(Date)
    deferral_entry_id: Mapped[int | None] = mapped_column(BigId)
    created_by_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("users.id"))

    entries: Mapped[list["RevenueEntry"]] = relationship(
        primaryjoin="RevenueEntry.schedule_id == RevenueSchedule.id",
        foreign_keys="RevenueEntry.schedule_id",
        order_by="RevenueEntry.id",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class RevenueEntry(IdMixin, CompanyScoped, Base):
    """Income of a schedule recognised up to one month end."""

    __tablename__ = "revenue_entries"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "schedule_id", "period_end"),
        _key("schedule_id", "revenue_schedules", "CASCADE"),
        _key("journal_entry_id", "journal_entries"),
    )

    schedule_id: Mapped[int] = mapped_column(BigId)
    period_end: Mapped[date] = mapped_column(Date)
    amount: Mapped[Money]
    journal_entry_id: Mapped[int | None] = mapped_column(BigId)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow_seconds)
