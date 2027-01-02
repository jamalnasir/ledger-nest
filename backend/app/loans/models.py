"""Loans the company has taken: what was borrowed, and each repayment."""

import enum
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    ForeignKeyConstraint,
    Numeric,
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


class Loan(IdMixin, CompanyScoped, TimestampMixin, Base):
    """Money borrowed, paid back in equal monthly instalments of principal and interest."""

    __tablename__ = "loans"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "company_id", "name"),
        _key("liability_account_id", "accounts"),
        _key("interest_account_id", "accounts"),
        _key("receipt_entry_id", "journal_entries"),
        CheckConstraint("principal > 0", name="principal_is_positive"),
    )

    name: Mapped[str] = mapped_column(String(200))
    lender: Mapped[str | None] = mapped_column(String(200))
    principal: Mapped[Money]
    # Percent a year. Zero for an interest-free loan.
    annual_rate: Mapped[Decimal] = mapped_column(Numeric(7, 4), default=Decimal(0))
    term_months: Mapped[int]
    # The day the money was received. The first instalment falls a month later.
    start_date: Mapped[date] = mapped_column(Date)
    # Where what is still owed sits, and where the interest goes.
    liability_account_id: Mapped[int] = mapped_column(BigId)
    interest_account_id: Mapped[int] = mapped_column(BigId)
    # The entry that put the money in the bank, if the loan was recorded with one.
    receipt_entry_id: Mapped[int | None] = mapped_column(BigId)

    payments: Mapped[list["LoanPayment"]] = relationship(
        primaryjoin="LoanPayment.loan_id == Loan.id",
        foreign_keys="LoanPayment.loan_id",
        order_by="LoanPayment.id",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class LoanPaymentStatus(enum.StrEnum):
    POSTED = "posted"
    VOID = "void"


class LoanPayment(IdMixin, CompanyScoped, Base):
    """One instalment paid: part of it repays the loan, the rest is interest."""

    __tablename__ = "loan_payments"
    __table_args__ = company_table_args(
        _key("loan_id", "loans", "CASCADE"),
        _key("paid_from_account_id", "accounts"),
        _key("journal_entry_id", "journal_entries"),
    )

    loan_id: Mapped[int] = mapped_column(BigId)
    # Which instalment of the schedule this is, from 1.
    instalment: Mapped[int]
    status: Mapped[LoanPaymentStatus] = mapped_column(
        str_enum(LoanPaymentStatus), default=LoanPaymentStatus.POSTED
    )
    payment_date: Mapped[date] = mapped_column(Date)
    principal: Mapped[Money]
    interest: Mapped[Money]
    paid_from_account_id: Mapped[int] = mapped_column(BigId)
    journal_entry_id: Mapped[int | None] = mapped_column(BigId)
    created_by_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow_seconds)
    voided_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
