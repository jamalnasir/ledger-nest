"""Approval rules, and the requests made under them.

A rule says that a kind of document above an amount needs someone senior to agree
before it can be posted. That is on top of the posting limit of a role and the second
person a company may ask for.
"""

import enum
from datetime import datetime
from decimal import Decimal

from sqlalchemy import ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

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
from app.tenancy.models import Role
from app.tenancy.scoping import CompanyScoped, company_table_args

# The kinds of document a rule can cover, and what each is called.
KINDS: dict[str, str] = {
    "invoice": "invoice",
    "credit_note": "credit note",
    "bill": "bill",
    "vendor_credit": "vendor credit",
    "journal_entry": "journal entry",
    "payroll": "payroll run",
}


class ApprovalRule(IdMixin, CompanyScoped, TimestampMixin, Base):
    __tablename__ = "approval_rules"
    __table_args__ = company_table_args(UniqueConstraint("tenant_id", "company_id", "kind"))

    kind: Mapped[str] = mapped_column(String(30))
    # Documents of this amount or more, in the company's currency, need approval.
    min_amount: Mapped[Money] = mapped_column(default=Decimal(0))
    # Who may approve: members with this role, or a higher one.
    approver_role: Mapped[Role] = mapped_column(str_enum(Role), default=Role.ADMIN)
    is_active: Mapped[bool] = mapped_column(default=True)


class RequestStatus(enum.StrEnum):
    PENDING = "pending"
    APPROVED = "approved"
    REJECTED = "rejected"


class ApprovalRequest(IdMixin, CompanyScoped, Base):
    """Someone asking for a document to be approved, and the answer."""

    __tablename__ = "approval_requests"
    __table_args__ = company_table_args(
        Index("ix_approval_requests_tenant_id_document", "tenant_id", "kind", "document_id"),
    )

    kind: Mapped[str] = mapped_column(String(30))
    document_id: Mapped[int] = mapped_column(BigId)
    # What the document came to when approval was asked. An approval counts only while
    # the document still comes to this.
    amount: Mapped[Money]
    # What to call the document in lists: its customer, vendor or description.
    summary: Mapped[str] = mapped_column(String(255))
    status: Mapped[RequestStatus] = mapped_column(
        str_enum(RequestStatus), default=RequestStatus.PENDING
    )
    note: Mapped[str | None] = mapped_column(String(500))
    requested_by_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("users.id"))
    requested_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow_seconds)
    decided_by_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("users.id"))
    decided_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    decision_note: Mapped[str | None] = mapped_column(String(500))
