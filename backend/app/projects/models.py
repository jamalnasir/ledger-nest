"""Projects: jobs done for a customer, the time spent on them, and what they earn."""

import enum
from datetime import date
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, BigId, IdMixin, Money, TimestampMixin, str_enum
from app.tenancy.scoping import CompanyScoped, company_table_args


def _key(column: str, table: str, ondelete: str = "RESTRICT") -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["tenant_id", column], [f"{table}.tenant_id", f"{table}.id"], ondelete=ondelete
    )


class ProjectStatus(enum.StrEnum):
    ACTIVE = "active"
    CLOSED = "closed"  # finished: no more time or documents are put on it


class Project(IdMixin, CompanyScoped, TimestampMixin, Base):
    """A job. Invoices, bills and expenses can name it, and time is recorded against it."""

    __tablename__ = "projects"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "company_id", "code"), _key("customer_id", "customers")
    )

    code: Mapped[str] = mapped_column(String(50))
    name: Mapped[str] = mapped_column(String(200))
    # Who the work is for. Empty for an internal project.
    customer_id: Mapped[int | None] = mapped_column(BigId)
    status: Mapped[ProjectStatus] = mapped_column(
        str_enum(ProjectStatus), default=ProjectStatus.ACTIVE
    )
    # What an hour is charged at, unless a time entry says otherwise.
    hourly_rate: Mapped[Money | None]
    # What the whole job is expected to cost, to compare with what it has cost.
    budget: Mapped[Money | None]
    notes: Mapped[str | None] = mapped_column(String(1000))


class TimeEntry(IdMixin, CompanyScoped, TimestampMixin, Base):
    """Hours someone worked on a project on one day."""

    __tablename__ = "time_entries"
    __table_args__ = company_table_args(
        _key("project_id", "projects"),
        CheckConstraint("hours > 0", name="hours_are_positive"),
        Index("ix_time_entries_tenant_id_project_id", "tenant_id", "project_id", "entry_date"),
    )

    project_id: Mapped[int] = mapped_column(BigId)
    entry_date: Mapped[date] = mapped_column(Date)
    # Who did the work: a name, not necessarily someone who signs in here.
    person: Mapped[str] = mapped_column(String(200))
    hours: Mapped[Decimal] = mapped_column(Numeric(9, 2))
    description: Mapped[str | None] = mapped_column(String(255))
    # Whether the customer is charged for it, and at what rate an hour.
    billable: Mapped[bool] = mapped_column(default=True)
    rate: Mapped[Money] = mapped_column(default=Decimal(0))
    # The invoice it was put on. Not a foreign key: a draft invoice can be deleted, and
    # the time is then unbilled again.
    invoice_id: Mapped[int | None] = mapped_column(BigId)
    created_by_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("users.id"))
