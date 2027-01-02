"""Automation rules: things the application does by itself, on a schedule."""

import enum
from datetime import date, datetime
from typing import Any

from sqlalchemy import JSON, Date, ForeignKeyConstraint, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, BigId, IdMixin, TimestampMixin, UtcDateTime, str_enum, utcnow_seconds
from app.tenancy.scoping import CompanyScoped, company_table_args


class RuleKind(enum.StrEnum):
    # Emails customers whose invoices are overdue.
    INVOICE_REMINDER = "invoice_reminder"
    # Makes a copy of an invoice every week, month, quarter or year.
    RECURRING_INVOICE = "recurring_invoice"


class AutomationRule(IdMixin, CompanyScoped, TimestampMixin, Base):
    __tablename__ = "automation_rules"
    __table_args__ = company_table_args(UniqueConstraint("tenant_id", "company_id", "name"))

    name: Mapped[str] = mapped_column(String(100))
    kind: Mapped[RuleKind] = mapped_column(str_enum(RuleKind))
    is_active: Mapped[bool] = mapped_column(default=True)
    # What the rule needs to know; its shape depends on the kind.
    config: Mapped[dict[str, Any]] = mapped_column(JSON)
    last_run_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    # What the last run did, in a sentence.
    last_result: Mapped[str | None] = mapped_column(String(500))


class AutomationMark(IdMixin, CompanyScoped, Base):
    """That a rule has dealt with something, such as reminding about one invoice, and
    when, so that it is not done again too soon.
    """

    __tablename__ = "automation_marks"
    __table_args__ = company_table_args(
        ForeignKeyConstraint(
            ["tenant_id", "rule_id"],
            ["automation_rules.tenant_id", "automation_rules.id"],
            ondelete="CASCADE",
        ),
        Index("ix_automation_marks_tenant_id_rule_id", "tenant_id", "rule_id", "subject_id"),
    )

    rule_id: Mapped[int] = mapped_column(BigId)
    subject_id: Mapped[int] = mapped_column(BigId)
    marked_on: Mapped[date] = mapped_column(Date)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow_seconds)
