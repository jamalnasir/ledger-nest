"""Purchases tables: vendors, bills and payments made.

Every table belongs to one company of a tenant, and every link is a composite foreign
key on (tenant_id, id),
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
from app.tenancy.scoping import CompanyScoped, company_table_args


def _account_key(column: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["tenant_id", column], ["accounts.tenant_id", "accounts.id"], ondelete="RESTRICT"
    )


class Vendor(IdMixin, CompanyScoped, TimestampMixin, Base):
    __tablename__ = "vendors"
    __table_args__ = company_table_args(UniqueConstraint("tenant_id", "company_id", "name"))

    name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(50))
    address: Mapped[str | None] = mapped_column(String(500))
    tax_number: Mapped[str | None] = mapped_column(String(50))
    # Two-letter country code, for tax reports and electronic invoices.
    country: Mapped[str | None] = mapped_column(String(2))
    # Days from the bill date to the due date, used when a bill gives no due date.
    payment_terms_days: Mapped[int] = mapped_column(default=30)
    is_active: Mapped[bool] = mapped_column(default=True)


class PurchaseSettings(IdMixin, CompanyScoped, TimestampMixin, Base):
    """One row per organisation: the account that holds what is owed to vendors."""

    __tablename__ = "purchase_settings"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "company_id"), _account_key("payable_account_id")
    )

    payable_account_id: Mapped[int] = mapped_column(BigId)


class BillStatus(enum.StrEnum):
    DRAFT = "draft"
    POSTED = "posted"
    VOID = "void"


class BillKind(enum.StrEnum):
    BILL = "bill"  # we owe the vendor
    VENDOR_CREDIT = "vendor_credit"  # the vendor owes us: a return, a discount, a correction


class Bill(IdMixin, CompanyScoped, Base):
    """A bill from a vendor, or a vendor credit, which is a bill the other way round.

    A draft can be edited and deleted. Posting gives it the next number of its kind and
    posts a journal entry; after that it cannot be changed. A posted bill with nothing
    paid or credited against it can be voided, which reverses its journal entry. So can a
    vendor credit that has not been applied to any bill.
    """

    __tablename__ = "bills"
    __table_args__ = company_table_args(
        # Bills and vendor credits are numbered separately.
        UniqueConstraint("tenant_id", "company_id", "kind", "number"),
        ForeignKeyConstraint(
            ["tenant_id", "vendor_id"], ["vendors.tenant_id", "vendors.id"], ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "journal_entry_id"],
            ["journal_entries.tenant_id", "journal_entries.id"],
            ondelete="RESTRICT",
        ),
        _account_key("payable_account_id"),
        ForeignKeyConstraint(
            ["tenant_id", "branch_id"], ["branches.tenant_id", "branches.id"], ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "department_id"],
            ["departments.tenant_id", "departments.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "project_id"], ["projects.tenant_id", "projects.id"], ondelete="RESTRICT"
        ),
        Index("ix_bills_tenant_id_vendor_id", "tenant_id", "vendor_id"),
        Index("ix_bills_tenant_id_bill_date", "tenant_id", "bill_date", "id"),
    )

    vendor_id: Mapped[int] = mapped_column(BigId)
    kind: Mapped[BillKind] = mapped_column(str_enum(BillKind), default=BillKind.BILL)
    # Our own number, given when the bill is posted.
    number: Mapped[int | None] = mapped_column(BigId)
    status: Mapped[BillStatus] = mapped_column(str_enum(BillStatus), default=BillStatus.DRAFT)
    bill_date: Mapped[date] = mapped_column(Date)
    due_date: Mapped[date] = mapped_column(Date)
    # The vendor's own invoice number. A vendor's number can be posted only once.
    reference: Mapped[str | None] = mapped_column(String(100))
    notes: Mapped[str | None] = mapped_column(String(1000))
    # Optional tags, copied to every line of the journal entry when it is posted.
    branch_id: Mapped[int | None] = mapped_column(BigId)
    department_id: Mapped[int | None] = mapped_column(BigId)
    # The project the document belongs to, for the project's income and costs.
    project_id: Mapped[int | None] = mapped_column(BigId)
    # The unit prices on the lines already contain the tax.
    prices_include_tax: Mapped[bool] = mapped_column(default=False)
    # Tax the company owes itself on reverse-charge lines. It is not part of `total`,
    # because the vendor is not paid it.
    reverse_tax_total: Mapped[Money] = mapped_column(default=Decimal(0))
    subtotal: Mapped[Money] = mapped_column(default=Decimal(0))
    tax_total: Mapped[Money] = mapped_column(default=Decimal(0))
    total: Mapped[Money] = mapped_column(default=Decimal(0))
    # Set on a document in another currency than the company's: the currency, and what
    # one unit of it was worth in the company's currency. All amounts here are in it.
    currency: Mapped[str | None] = mapped_column(String(3))
    exchange_rate: Mapped[Decimal | None] = mapped_column(Numeric(18, 8))
    # The total in the company's currency, as posted to accounts payable. Set on posting.
    base_total: Mapped[Money] = mapped_column(default=Decimal(0))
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


class BillLine(IdMixin, CompanyScoped, Base):
    """One line of a bill. `amount` is quantity times unit price, before tax."""

    __tablename__ = "bill_lines"
    __table_args__ = company_table_args(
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
        ForeignKeyConstraint(
            ["tenant_id", "item_id"], ["items.tenant_id", "items.id"], ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "warehouse_id"],
            ["warehouses.tenant_id", "warehouses.id"],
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
    # The product or service the line was filled in from, if any.
    item_id: Mapped[int | None] = mapped_column(BigId)
    # Where a stock item on the line is taken from or put. Empty: the default warehouse.
    warehouse_id: Mapped[int | None] = mapped_column(BigId)
    # The percentage at the time the line was saved; a later change of the rate leaves it.
    tax_percent: Mapped[Decimal] = mapped_column(Numeric(7, 4), default=Decimal(0))
    amount: Mapped[Money]
    tax_amount: Mapped[Money] = mapped_column(default=Decimal(0))
    # Tax the company accounts for itself on a reverse-charge line.
    reverse_tax_amount: Mapped[Money] = mapped_column(default=Decimal(0))


class PaymentStatus(enum.StrEnum):
    POSTED = "posted"
    VOID = "void"


class VendorPayment(IdMixin, CompanyScoped, Base):
    """Money paid to a vendor, shared out over their bills.

    Whatever is not shared out stays with the vendor as credit (a prepayment), and can be
    applied to bills later. A payment is posted to the ledger as it is recorded. Its
    amount cannot be changed afterwards; voiding it reverses its journal entry and the
    bills it paid are owed again.
    """

    __tablename__ = "vendor_payments"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "company_id", "number"),
        UniqueConstraint("tenant_id", "company_id", "idempotency_key"),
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
    # Set on a document in another currency than the company's: the currency, and what
    # one unit of it was worth in the company's currency. All amounts here are in it.
    currency: Mapped[str | None] = mapped_column(String(3))
    exchange_rate: Mapped[Decimal | None] = mapped_column(Numeric(18, 8))
    # The amount in the company's currency.
    base_amount: Mapped[Money] = mapped_column(default=Decimal(0))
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


class BillAllocation(IdMixin, CompanyScoped, Base):
    """The part of a payment that pays one bill."""

    __tablename__ = "bill_allocations"
    __table_args__ = company_table_args(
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
    # What that was in the company's currency: on the document settled, and on the
    # payment. They differ when the two were booked at different rates.
    base_amount: Mapped[Money] = mapped_column(default=Decimal(0))
    payment_base_amount: Mapped[Money] = mapped_column(default=Decimal(0))
    # The day the money was put against the bill: the payment date, or later for credit
    # that was applied afterwards. Reports as of an earlier date leave it out.
    allocated_on: Mapped[date] = mapped_column(Date)


class CreditAllocation(IdMixin, CompanyScoped, Base):
    """The part of a vendor credit that settles one bill."""

    __tablename__ = "vendor_credit_allocations"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "vendor_credit_id", "bill_id"),
        ForeignKeyConstraint(
            ["tenant_id", "vendor_credit_id"], ["bills.tenant_id", "bills.id"], ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "bill_id"], ["bills.tenant_id", "bills.id"], ondelete="RESTRICT"
        ),
        CheckConstraint("amount > 0", name="amount_is_positive"),
        Index("ix_vendor_credit_allocations_tenant_id_bill_id", "tenant_id", "bill_id"),
    )

    vendor_credit_id: Mapped[int] = mapped_column(BigId)
    bill_id: Mapped[int] = mapped_column(BigId)
    amount: Mapped[Money]
    # What that was in the company's currency: on the document settled, and on the
    # credit it was taken from. They differ when the two were booked at different rates.
    base_amount: Mapped[Money] = mapped_column(default=Decimal(0))
    credit_base_amount: Mapped[Money] = mapped_column(default=Decimal(0))
    allocated_on: Mapped[date] = mapped_column(Date)


class OrderStatus(enum.StrEnum):
    DRAFT = "draft"
    APPROVED = "approved"  # sent to the vendor; waiting for the goods and the bill
    CANCELLED = "cancelled"


class PurchaseOrder(IdMixin, CompanyScoped, Base):
    """An order placed with a vendor. It posts nothing to the ledger.

    A draft can be edited and deleted. Approving gives it the next order number. When the
    vendor's bill arrives, the order is turned into a draft bill with the same lines.
    """

    __tablename__ = "purchase_orders"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "company_id", "number"),
        ForeignKeyConstraint(
            ["tenant_id", "vendor_id"], ["vendors.tenant_id", "vendors.id"], ondelete="RESTRICT"
        ),
        Index("ix_purchase_orders_tenant_id_vendor_id", "tenant_id", "vendor_id"),
    )

    vendor_id: Mapped[int] = mapped_column(BigId)
    number: Mapped[int | None] = mapped_column(BigId)
    status: Mapped[OrderStatus] = mapped_column(str_enum(OrderStatus), default=OrderStatus.DRAFT)
    order_date: Mapped[date] = mapped_column(Date)
    # When the goods or services are expected.
    expected_date: Mapped[date | None] = mapped_column(Date)
    reference: Mapped[str | None] = mapped_column(String(100))
    notes: Mapped[str | None] = mapped_column(String(1000))
    prices_include_tax: Mapped[bool] = mapped_column(default=False)
    subtotal: Mapped[Money] = mapped_column(default=Decimal(0))
    tax_total: Mapped[Money] = mapped_column(default=Decimal(0))
    total: Mapped[Money] = mapped_column(default=Decimal(0))
    # The bill made from this order. Not a foreign key: a draft bill can be deleted, and
    # the order is then open again.
    bill_id: Mapped[int | None] = mapped_column(BigId)
    created_by_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow_seconds)
    approved_at: Mapped[datetime | None] = mapped_column(UtcDateTime)

    lines: Mapped[list["PurchaseOrderLine"]] = relationship(
        primaryjoin="PurchaseOrderLine.order_id == PurchaseOrder.id",
        foreign_keys="PurchaseOrderLine.order_id",
        order_by="PurchaseOrderLine.line_no",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class PurchaseOrderLine(IdMixin, CompanyScoped, Base):
    __tablename__ = "purchase_order_lines"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "order_id", "line_no"),
        ForeignKeyConstraint(
            ["tenant_id", "order_id"],
            ["purchase_orders.tenant_id", "purchase_orders.id"],
            ondelete="CASCADE",
        ),
        _account_key("account_id"),
        ForeignKeyConstraint(
            ["tenant_id", "tax_rate_id"],
            ["tax_rates.tenant_id", "tax_rates.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "item_id"], ["items.tenant_id", "items.id"], ondelete="RESTRICT"
        ),
    )

    order_id: Mapped[int] = mapped_column(BigId)
    line_no: Mapped[int]
    description: Mapped[str] = mapped_column(String(255))
    quantity: Mapped[Decimal] = mapped_column(Numeric(19, 4))
    unit_price: Mapped[Money]
    account_id: Mapped[int] = mapped_column(BigId)
    tax_rate_id: Mapped[int | None] = mapped_column(BigId)
    # The product or service the line was filled in from, if any.
    item_id: Mapped[int | None] = mapped_column(BigId)
    tax_percent: Mapped[Decimal] = mapped_column(Numeric(7, 4), default=Decimal(0))
    amount: Mapped[Money]
    tax_amount: Mapped[Money] = mapped_column(default=Decimal(0))


class ExpenseStatus(enum.StrEnum):
    POSTED = "posted"
    VOID = "void"


class Expense(IdMixin, CompanyScoped, Base):
    """Something paid for on the spot, from a bank, cash or card account: a taxi, a
    subscription, a lunch. There is no bill to wait for and nothing stays owed, so it is
    posted as it is recorded. Voiding it reverses its journal entry.
    """

    __tablename__ = "expenses"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "company_id", "number"),
        UniqueConstraint("tenant_id", "company_id", "idempotency_key"),
        ForeignKeyConstraint(
            ["tenant_id", "vendor_id"], ["vendors.tenant_id", "vendors.id"], ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "journal_entry_id"],
            ["journal_entries.tenant_id", "journal_entries.id"],
            ondelete="RESTRICT",
        ),
        _account_key("paid_from_account_id"),
        ForeignKeyConstraint(
            ["tenant_id", "branch_id"], ["branches.tenant_id", "branches.id"], ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "department_id"],
            ["departments.tenant_id", "departments.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "project_id"], ["projects.tenant_id", "projects.id"], ondelete="RESTRICT"
        ),
        Index("ix_expenses_tenant_id_expense_date", "tenant_id", "expense_date"),
    )

    number: Mapped[int] = mapped_column(BigId)
    status: Mapped[ExpenseStatus] = mapped_column(
        str_enum(ExpenseStatus), default=ExpenseStatus.POSTED
    )
    expense_date: Mapped[date] = mapped_column(Date)
    # The bank, cash or card account the money came out of.
    paid_from_account_id: Mapped[int] = mapped_column(BigId)
    # Who was paid: a vendor on file, or just a name.
    vendor_id: Mapped[int | None] = mapped_column(BigId)
    payee: Mapped[str | None] = mapped_column(String(200))
    reference: Mapped[str | None] = mapped_column(String(100))
    notes: Mapped[str | None] = mapped_column(String(1000))
    branch_id: Mapped[int | None] = mapped_column(BigId)
    department_id: Mapped[int | None] = mapped_column(BigId)
    # The project the document belongs to, for the project's income and costs.
    project_id: Mapped[int | None] = mapped_column(BigId)
    # Receipts usually show what was paid, tax and all.
    prices_include_tax: Mapped[bool] = mapped_column(default=True)
    subtotal: Mapped[Money] = mapped_column(default=Decimal(0))
    tax_total: Mapped[Money] = mapped_column(default=Decimal(0))
    reverse_tax_total: Mapped[Money] = mapped_column(default=Decimal(0))
    total: Mapped[Money] = mapped_column(default=Decimal(0))
    journal_entry_id: Mapped[int | None] = mapped_column(BigId)
    # A client-chosen key: sending the same request twice records one expense, not two.
    idempotency_key: Mapped[str | None] = mapped_column(String(100))
    idempotency_hash: Mapped[str | None] = mapped_column(String(64))
    created_by_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow_seconds)
    voided_at: Mapped[datetime | None] = mapped_column(UtcDateTime)

    lines: Mapped[list["ExpenseLine"]] = relationship(
        primaryjoin="ExpenseLine.expense_id == Expense.id",
        foreign_keys="ExpenseLine.expense_id",
        order_by="ExpenseLine.line_no",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class ExpenseLine(IdMixin, CompanyScoped, Base):
    """One thing paid for. `amount` is without tax, whichever way it was typed."""

    __tablename__ = "expense_lines"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "expense_id", "line_no"),
        ForeignKeyConstraint(
            ["tenant_id", "expense_id"], ["expenses.tenant_id", "expenses.id"], ondelete="CASCADE"
        ),
        _account_key("account_id"),
        ForeignKeyConstraint(
            ["tenant_id", "tax_rate_id"],
            ["tax_rates.tenant_id", "tax_rates.id"],
            ondelete="RESTRICT",
        ),
    )

    expense_id: Mapped[int] = mapped_column(BigId)
    line_no: Mapped[int]
    description: Mapped[str] = mapped_column(String(255))
    # The expense or asset account the line is debited to.
    account_id: Mapped[int] = mapped_column(BigId)
    tax_rate_id: Mapped[int | None] = mapped_column(BigId)
    tax_percent: Mapped[Decimal] = mapped_column(Numeric(7, 4), default=Decimal(0))
    amount: Mapped[Money]
    tax_amount: Mapped[Money] = mapped_column(default=Decimal(0))
    reverse_tax_amount: Mapped[Money] = mapped_column(default=Decimal(0))
