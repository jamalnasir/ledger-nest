"""Purchases tables: vendors, bills and payments made.

Every table is tenant-scoped and every link is a composite foreign key on (tenant_id, id),
the same as in the general ledger. Tax on bill lines uses the tax rates of the sales module.
"""

import enum
from datetime import date, datetime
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
from app.tenancy.scoping import TenantScoped, tenant_table_args


def _account_key(column: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["tenant_id", column], ["accounts.tenant_id", "accounts.id"], ondelete="RESTRICT"
    )


class Vendor(IdMixin, TenantScoped, TimestampMixin, Base):
    __tablename__ = "vendors"
    __table_args__ = tenant_table_args(UniqueConstraint("tenant_id", "name"))

    name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(50))
    address: Mapped[str | None] = mapped_column(String(500))
    tax_number: Mapped[str | None] = mapped_column(String(50))
    # Days from the bill date to the due date, used when a bill gives no due date.
    payment_terms_days: Mapped[int] = mapped_column(default=30)
    is_active: Mapped[bool] = mapped_column(default=True)


class PurchaseSettings(IdMixin, TenantScoped, TimestampMixin, Base):
    """One row per organisation: the account that holds what is owed to vendors."""

    __tablename__ = "purchase_settings"
    __table_args__ = tenant_table_args(
        UniqueConstraint("tenant_id"), _account_key("payable_account_id")
    )

    payable_account_id: Mapped[int] = mapped_column(BigId)


class BillStatus(enum.StrEnum):
    DRAFT = "draft"
    POSTED = "posted"
    VOID = "void"


class Bill(IdMixin, TenantScoped, Base):
    """A bill from a vendor.

    A draft can be edited and deleted. Posting gives it the next bill number and posts a
    journal entry; after that it cannot be changed. A posted bill with no payments against
    it can be voided, which reverses its journal entry.
    """

    __tablename__ = "bills"
    __table_args__ = tenant_table_args(
        UniqueConstraint("tenant_id", "number"),
        ForeignKeyConstraint(
            ["tenant_id", "vendor_id"], ["vendors.tenant_id", "vendors.id"], ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "journal_entry_id"],
            ["journal_entries.tenant_id", "journal_entries.id"],
            ondelete="RESTRICT",
        ),
        _account_key("payable_account_id"),
        Index("ix_bills_tenant_id_vendor_id", "tenant_id", "vendor_id"),
        Index("ix_bills_tenant_id_bill_date", "tenant_id", "bill_date", "id"),
    )

    vendor_id: Mapped[int] = mapped_column(BigId)
    # Our own number, given when the bill is posted.
    number: Mapped[int | None] = mapped_column(BigId)
    status: Mapped[BillStatus] = mapped_column(str_enum(BillStatus), default=BillStatus.DRAFT)
    bill_date: Mapped[date] = mapped_column(Date)
    due_date: Mapped[date] = mapped_column(Date)
    # The vendor's own invoice number. A vendor's number can be posted only once.
    reference: Mapped[str | None] = mapped_column(String(100))
    notes: Mapped[str | None] = mapped_column(String(1000))
    subtotal: Mapped[Money] = mapped_column(default=Decimal(0))
    tax_total: Mapped[Money] = mapped_column(default=Decimal(0))
    total: Mapped[Money] = mapped_column(default=Decimal(0))
    # Both are set when the bill is posted.
    payable_account_id: Mapped[int | None] = mapped_column(BigId)
    journal_entry_id: Mapped[int | None] = mapped_column(BigId)
    created_by_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow_seconds)
    posted_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    voided_at: Mapped[datetime | None] = mapped_column(UtcDateTime)

    lines: Mapped[list["BillLine"]] = relationship(
        primaryjoin="BillLine.bill_id == Bill.id",
        foreign_keys="BillLine.bill_id",
        order_by="BillLine.line_no",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class BillLine(IdMixin, TenantScoped, Base):
    """One line of a bill. `amount` is quantity times unit price, before tax."""

    __tablename__ = "bill_lines"
    __table_args__ = tenant_table_args(
        UniqueConstraint("tenant_id", "bill_id", "line_no"),
        ForeignKeyConstraint(
            ["tenant_id", "bill_id"], ["bills.tenant_id", "bills.id"], ondelete="CASCADE"
        ),
        _account_key("account_id"),
        ForeignKeyConstraint(
            ["tenant_id", "tax_rate_id"],
            ["tax_rates.tenant_id", "tax_rates.id"],
            ondelete="RESTRICT",
        ),
    )

    bill_id: Mapped[int] = mapped_column(BigId)
    line_no: Mapped[int]
    description: Mapped[str] = mapped_column(String(255))
    quantity: Mapped[Decimal] = mapped_column(Numeric(19, 4))
    unit_price: Mapped[Money]
    # The expense or asset account the line is debited to.
    account_id: Mapped[int] = mapped_column(BigId)
    tax_rate_id: Mapped[int | None] = mapped_column(BigId)
    # The percentage at the time the line was saved; a later change of the rate leaves it.
    tax_percent: Mapped[Decimal] = mapped_column(Numeric(7, 4), default=Decimal(0))
    amount: Mapped[Money]
    tax_amount: Mapped[Money] = mapped_column(default=Decimal(0))


class PaymentStatus(enum.StrEnum):
    POSTED = "posted"
    VOID = "void"


class VendorPayment(IdMixin, TenantScoped, Base):
    """Money paid to a vendor, shared out over one or more of their bills.

    A payment is posted to the ledger as it is recorded. It cannot be changed afterwards;
    voiding it reverses its journal entry and the bills it paid are owed again.
    """

    __tablename__ = "vendor_payments"
    __table_args__ = tenant_table_args(
        UniqueConstraint("tenant_id", "number"),
        UniqueConstraint("tenant_id", "idempotency_key"),
        ForeignKeyConstraint(
            ["tenant_id", "vendor_id"], ["vendors.tenant_id", "vendors.id"], ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "journal_entry_id"],
            ["journal_entries.tenant_id", "journal_entries.id"],
            ondelete="RESTRICT",
        ),
        _account_key("payment_account_id"),
        CheckConstraint("amount > 0", name="amount_is_positive"),
        Index("ix_vendor_payments_tenant_id_vendor_id", "tenant_id", "vendor_id"),
    )

    vendor_id: Mapped[int] = mapped_column(BigId)
    number: Mapped[int] = mapped_column(BigId)
    status: Mapped[PaymentStatus] = mapped_column(
        str_enum(PaymentStatus), default=PaymentStatus.POSTED
    )
    payment_date: Mapped[date] = mapped_column(Date)
    amount: Mapped[Money]
    # The bank or cash account the money came out of.
    payment_account_id: Mapped[int] = mapped_column(BigId)
    reference: Mapped[str | None] = mapped_column(String(100))
    notes: Mapped[str | None] = mapped_column(String(1000))
    journal_entry_id: Mapped[int | None] = mapped_column(BigId)
    # A client-chosen key: sending the same request twice records one payment, not two.
    idempotency_key: Mapped[str | None] = mapped_column(String(100))
    idempotency_hash: Mapped[str | None] = mapped_column(String(64))
    created_by_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow_seconds)
    voided_at: Mapped[datetime | None] = mapped_column(UtcDateTime)

    allocations: Mapped[list["BillAllocation"]] = relationship(
        primaryjoin="BillAllocation.payment_id == VendorPayment.id",
        foreign_keys="BillAllocation.payment_id",
        order_by="BillAllocation.id",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class BillAllocation(IdMixin, TenantScoped, Base):
    """The part of a payment that pays one bill."""

    __tablename__ = "bill_allocations"
    __table_args__ = tenant_table_args(
        UniqueConstraint("tenant_id", "payment_id", "bill_id"),
        ForeignKeyConstraint(
            ["tenant_id", "payment_id"],
            ["vendor_payments.tenant_id", "vendor_payments.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "bill_id"], ["bills.tenant_id", "bills.id"], ondelete="RESTRICT"
        ),
        CheckConstraint("amount > 0", name="amount_is_positive"),
        Index("ix_bill_allocations_tenant_id_bill_id", "tenant_id", "bill_id"),
    )

    payment_id: Mapped[int] = mapped_column(BigId)
    bill_id: Mapped[int] = mapped_column(BigId)
    amount: Mapped[Money]
