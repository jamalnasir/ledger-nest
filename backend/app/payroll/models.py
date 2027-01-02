"""Payroll runs: what a pay period cost, as worked out by a payroll or HR system."""

import enum
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import Date, ForeignKey, ForeignKeyConstraint, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, BigId, IdMixin, Money, UtcDateTime, str_enum, utcnow_seconds
from app.tenancy.scoping import CompanyScoped, company_table_args


def _key(column: str, table: str, ondelete: str = "RESTRICT") -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["tenant_id", column], [f"{table}.tenant_id", f"{table}.id"], ondelete=ondelete
    )


class PayrollStatus(enum.StrEnum):
    DRAFT = "draft"  # received, waiting to be checked
    POSTED = "posted"
    VOID = "void"


class PayrollRun(IdMixin, CompanyScoped, Base):
    """The pay of one period. This application does not work pay out: it takes the
    figures, and posts them to the ledger once someone has checked them.
    """

    __tablename__ = "payroll_runs"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "company_id", "number"),
        # The same run sent twice by the system it comes from is taken once.
        UniqueConstraint("tenant_id", "company_id", "source", "external_id"),
        _key("journal_entry_id", "journal_entries"),
    )

    number: Mapped[int | None] = mapped_column(BigId)
    status: Mapped[PayrollStatus] = mapped_column(
        str_enum(PayrollStatus), default=PayrollStatus.DRAFT
    )
    period_start: Mapped[date] = mapped_column(Date)
    period_end: Mapped[date] = mapped_column(Date)
    # The day the entry is dated: usually the day people are paid.
    pay_date: Mapped[date] = mapped_column(Date)
    # Where it came from, such as "ihrms" or "manual", and its id there.
    source: Mapped[str] = mapped_column(String(30), default="manual")
    external_id: Mapped[str | None] = mapped_column(String(100))
    notes: Mapped[str | None] = mapped_column(String(500))
    gross: Mapped[Money] = mapped_column(default=Decimal(0))
    deductions: Mapped[Money] = mapped_column(default=Decimal(0))
    employer_cost: Mapped[Money] = mapped_column(default=Decimal(0))
    net: Mapped[Money] = mapped_column(default=Decimal(0))
    journal_entry_id: Mapped[int | None] = mapped_column(BigId)
    created_by_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow_seconds)
    posted_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    voided_at: Mapped[datetime | None] = mapped_column(UtcDateTime)

    lines: Mapped[list["PayrollLine"]] = relationship(
        primaryjoin="PayrollLine.run_id == PayrollRun.id",
        foreign_keys="PayrollLine.run_id",
        order_by="PayrollLine.line_no",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class PayrollLine(IdMixin, CompanyScoped, Base):
    """One person's pay in a run."""

    __tablename__ = "payroll_lines"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "run_id", "line_no"),
        _key("run_id", "payroll_runs", "CASCADE"),
    )

    run_id: Mapped[int] = mapped_column(BigId)
    line_no: Mapped[int]
    employee_code: Mapped[str | None] = mapped_column(String(50))
    employee_name: Mapped[str] = mapped_column(String(200))
    # Pay before anything is taken off.
    gross: Mapped[Money]
    # Taken off the employee's pay: tax, social security, loan repayments.
    deductions: Mapped[Money] = mapped_column(default=Decimal(0))
    # Paid by the employer on top of the gross: its own social security, pension.
    employer_cost: Mapped[Money] = mapped_column(default=Decimal(0))
