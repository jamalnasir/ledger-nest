"""Sales tables: customers, tax rates, invoices and payments received.

Every table belongs to one company of a tenant, and every link is a composite foreign
key on (tenant_id, id),
the same as in the general ledger.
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


class Customer(IdMixin, CompanyScoped, TimestampMixin, Base):
    __tablename__ = "customers"
    __table_args__ = company_table_args(UniqueConstraint("tenant_id", "company_id", "name"))

    name: Mapped[str] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(255))
    phone: Mapped[str | None] = mapped_column(String(50))
    address: Mapped[str | None] = mapped_column(String(500))
    tax_number: Mapped[str | None] = mapped_column(String(50))
    # Two-letter country code, for tax reports and electronic invoices.
    country: Mapped[str | None] = mapped_column(String(2))
    # Days from the invoice date to the due date, used when an invoice gives no due date.
    payment_terms_days: Mapped[int] = mapped_column(default=30)
    is_active: Mapped[bool] = mapped_column(default=True)


class TaxKind(enum.StrEnum):
    """How a tax rate is treated. The same five cover VAT, GST and sales tax everywhere;
    what differs between countries is the rates, which are data.
    """

    STANDARD = "standard"  # tax is charged at the rate (a reduced rate is also this)
    ZERO = "zero"  # taxable at 0%: reported, and tax on costs can be claimed
    EXEMPT = "exempt"  # no tax, and reported apart from zero-rated
    OUT_OF_SCOPE = "out_of_scope"  # outside the tax altogether
    # The buyer accounts for the tax instead of the seller: on a bill the tax is both
    # owed and (as far as it is recoverable) claimed; on an invoice none is charged.
    REVERSE_CHARGE = "reverse_charge"


class TaxRate(IdMixin, CompanyScoped, TimestampMixin, Base):
    """A tax: a percentage, how it is treated, and the accounts it is posted to.

    A rate with components is a group: several taxes charged together, such as a federal
    and a provincial tax. Its percentage is the sum of theirs, and each part is posted
    to its own accounts.
    """

    __tablename__ = "tax_rates"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "company_id", "name"),
        _account_key("account_id"),
        _account_key("purchase_account_id"),
        CheckConstraint("rate >= 0 AND rate <= 100", name="rate_is_a_percentage"),
        CheckConstraint(
            "recoverable_percent >= 0 AND recoverable_percent <= 100",
            name="recoverable_is_a_percentage",
        ),
    )

    name: Mapped[str] = mapped_column(String(100))
    rate: Mapped[Decimal] = mapped_column(Numeric(7, 4))
    kind: Mapped[TaxKind] = mapped_column(str_enum(TaxKind), default=TaxKind.STANDARD)
    # Tax charged on sales is owed to the tax office: a liability account.
    account_id: Mapped[int] = mapped_column(BigId)
    # Where tax paid on purchases goes. Empty: the same account, so it holds the net owed.
    purchase_account_id: Mapped[int | None] = mapped_column(BigId)
    # The share of tax paid on purchases that can be claimed back. The rest is a cost and
    # is added to the expense or asset of the line. 0 for a sales tax that is never claimed.
    recoverable_percent: Mapped[Decimal] = mapped_column(Numeric(7, 4), default=Decimal(100))
    is_active: Mapped[bool] = mapped_column(default=True)

    components: Mapped[list["TaxRateComponent"]] = relationship(
        back_populates="group",
        cascade="all, delete-orphan",
        foreign_keys="TaxRateComponent.group_id",
        order_by="TaxRateComponent.position",
    )


class TaxRateComponent(IdMixin, CompanyScoped, Base):
    """One of the taxes a group rate is made of."""

    __tablename__ = "tax_rate_components"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "group_id", "component_id"),
        ForeignKeyConstraint(
            ["tenant_id", "group_id"], ["tax_rates.tenant_id", "tax_rates.id"], ondelete="CASCADE"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "component_id"],
            ["tax_rates.tenant_id", "tax_rates.id"],
            ondelete="RESTRICT",
        ),
    )

    group_id: Mapped[int] = mapped_column(BigId)
    component_id: Mapped[int] = mapped_column(BigId)
    position: Mapped[int] = mapped_column(default=0)

    group: Mapped[TaxRate] = relationship(back_populates="components", foreign_keys=[group_id])
    component: Mapped[TaxRate] = relationship(foreign_keys=[component_id], lazy="joined")


class SalesSettings(IdMixin, CompanyScoped, TimestampMixin, Base):
    """One row per organisation: the account that holds what customers owe."""

    __tablename__ = "sales_settings"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "company_id"), _account_key("receivable_account_id")
    )

    receivable_account_id: Mapped[int] = mapped_column(BigId)


class InvoiceStatus(enum.StrEnum):
    DRAFT = "draft"
    POSTED = "posted"
    VOID = "void"


class InvoiceKind(enum.StrEnum):
    INVOICE = "invoice"  # the customer owes us
    CREDIT_NOTE = "credit_note"  # we owe the customer: a return, a discount, a correction


class Invoice(IdMixin, CompanyScoped, Base):
    """A sales invoice, or a credit note, which is an invoice the other way round.

    A draft can be edited and deleted. Posting gives it the next number of its kind and
    posts a journal entry; after that it cannot be changed. A posted invoice with nothing
    paid or credited against it can be voided, which reverses its journal entry. So can a
    credit note that has not been applied to any invoice.
    """

    __tablename__ = "invoices"
    __table_args__ = company_table_args(
        # Invoices and credit notes are numbered separately.
        UniqueConstraint("tenant_id", "company_id", "kind", "number"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "journal_entry_id"],
            ["journal_entries.tenant_id", "journal_entries.id"],
            ondelete="RESTRICT",
        ),
        _account_key("receivable_account_id"),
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
        Index("ix_invoices_tenant_id_customer_id", "tenant_id", "customer_id"),
        Index("ix_invoices_tenant_id_invoice_date", "tenant_id", "invoice_date", "id"),
    )

    customer_id: Mapped[int] = mapped_column(BigId)
    kind: Mapped[InvoiceKind] = mapped_column(str_enum(InvoiceKind), default=InvoiceKind.INVOICE)
    number: Mapped[int | None] = mapped_column(BigId)
    status: Mapped[InvoiceStatus] = mapped_column(
        str_enum(InvoiceStatus), default=InvoiceStatus.DRAFT
    )
    invoice_date: Mapped[date] = mapped_column(Date)
    due_date: Mapped[date] = mapped_column(Date)
    reference: Mapped[str | None] = mapped_column(String(100))
    notes: Mapped[str | None] = mapped_column(String(1000))
    # Optional tags, copied to every line of the journal entry when it is posted.
    branch_id: Mapped[int | None] = mapped_column(BigId)
    department_id: Mapped[int | None] = mapped_column(BigId)
    # The project the document belongs to, for the project's income and costs.
    project_id: Mapped[int | None] = mapped_column(BigId)
    # The unit prices on the lines already contain the tax. `amount` on a line is always
    # without tax, whichever way the prices were typed.
    prices_include_tax: Mapped[bool] = mapped_column(default=False)
    subtotal: Mapped[Money] = mapped_column(default=Decimal(0))
    tax_total: Mapped[Money] = mapped_column(default=Decimal(0))
    total: Mapped[Money] = mapped_column(default=Decimal(0))
    # Set on a document in another currency than the company's: the currency, and what
    # one unit of it was worth in the company's currency. All amounts here are in it.
    currency: Mapped[str | None] = mapped_column(String(3))
    exchange_rate: Mapped[Decimal | None] = mapped_column(Numeric(18, 8))
    # The total in the company's currency, as posted to accounts receivable. Set on posting.
    base_total: Mapped[Money] = mapped_column(default=Decimal(0))
    # Both are set when the invoice is posted.
    receivable_account_id: Mapped[int | None] = mapped_column(BigId)
    journal_entry_id: Mapped[int | None] = mapped_column(BigId)
    created_by_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow_seconds)
    posted_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    voided_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    # When it was last emailed to the customer. Kept apart from the immutable posting.
    sent_at: Mapped[datetime | None] = mapped_column(UtcDateTime)

    lines: Mapped[list["InvoiceLine"]] = relationship(
        primaryjoin="InvoiceLine.invoice_id == Invoice.id",
        foreign_keys="InvoiceLine.invoice_id",
        order_by="InvoiceLine.line_no",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class InvoiceLine(IdMixin, CompanyScoped, Base):
    """One line of an invoice. `amount` is quantity times unit price, before tax."""

    __tablename__ = "invoice_lines"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "invoice_id", "line_no"),
        ForeignKeyConstraint(
            ["tenant_id", "invoice_id"], ["invoices.tenant_id", "invoices.id"], ondelete="CASCADE"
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

    invoice_id: Mapped[int] = mapped_column(BigId)
    line_no: Mapped[int]
    description: Mapped[str] = mapped_column(String(255))
    quantity: Mapped[Decimal] = mapped_column(Numeric(19, 4))
    unit_price: Mapped[Money]
    # The income account the line is credited to.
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


class PaymentStatus(enum.StrEnum):
    POSTED = "posted"
    VOID = "void"


class CustomerPayment(IdMixin, CompanyScoped, Base):
    """Money received from a customer, shared out over their invoices.

    Whatever is not shared out stays on the customer's account as credit, and can be
    applied to invoices later. A payment is posted to the ledger as it is recorded. Its
    amount cannot be changed afterwards; voiding it reverses its journal entry and frees
    the invoices it paid.
    """

    __tablename__ = "customer_payments"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "company_id", "number"),
        UniqueConstraint("tenant_id", "company_id", "idempotency_key"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "journal_entry_id"],
            ["journal_entries.tenant_id", "journal_entries.id"],
            ondelete="RESTRICT",
        ),
        _account_key("deposit_account_id"),
        CheckConstraint("amount > 0", name="amount_is_positive"),
        Index("ix_customer_payments_tenant_id_customer_id", "tenant_id", "customer_id"),
    )

    customer_id: Mapped[int] = mapped_column(BigId)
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
    # The bank or cash account the money went into.
    deposit_account_id: Mapped[int] = mapped_column(BigId)
    reference: Mapped[str | None] = mapped_column(String(100))
    notes: Mapped[str | None] = mapped_column(String(1000))
    journal_entry_id: Mapped[int | None] = mapped_column(BigId)
    # A client-chosen key: sending the same request twice records one payment, not two.
    idempotency_key: Mapped[str | None] = mapped_column(String(100))
    idempotency_hash: Mapped[str | None] = mapped_column(String(64))
    created_by_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow_seconds)
    voided_at: Mapped[datetime | None] = mapped_column(UtcDateTime)

    allocations: Mapped[list["PaymentAllocation"]] = relationship(
        primaryjoin="PaymentAllocation.payment_id == CustomerPayment.id",
        foreign_keys="PaymentAllocation.payment_id",
        order_by="PaymentAllocation.id",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class PaymentAllocation(IdMixin, CompanyScoped, Base):
    """The part of a payment that pays one invoice."""

    __tablename__ = "payment_allocations"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "payment_id", "invoice_id"),
        ForeignKeyConstraint(
            ["tenant_id", "payment_id"],
            ["customer_payments.tenant_id", "customer_payments.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "invoice_id"], ["invoices.tenant_id", "invoices.id"], ondelete="RESTRICT"
        ),
        CheckConstraint("amount > 0", name="amount_is_positive"),
        Index("ix_payment_allocations_tenant_id_invoice_id", "tenant_id", "invoice_id"),
    )

    payment_id: Mapped[int] = mapped_column(BigId)
    invoice_id: Mapped[int] = mapped_column(BigId)
    amount: Mapped[Money]
    # What that was in the company's currency: on the document settled, and on the
    # payment. They differ when the two were booked at different rates.
    base_amount: Mapped[Money] = mapped_column(default=Decimal(0))
    payment_base_amount: Mapped[Money] = mapped_column(default=Decimal(0))
    # The day the money was put against the invoice: the payment date, or later for credit
    # that was applied afterwards. Reports as of an earlier date leave it out.
    allocated_on: Mapped[date] = mapped_column(Date)


class CreditAllocation(IdMixin, CompanyScoped, Base):
    """The part of a credit note that settles one invoice."""

    __tablename__ = "credit_allocations"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "credit_note_id", "invoice_id"),
        ForeignKeyConstraint(
            ["tenant_id", "credit_note_id"],
            ["invoices.tenant_id", "invoices.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "invoice_id"], ["invoices.tenant_id", "invoices.id"], ondelete="RESTRICT"
        ),
        CheckConstraint("amount > 0", name="amount_is_positive"),
        Index("ix_credit_allocations_tenant_id_invoice_id", "tenant_id", "invoice_id"),
    )

    credit_note_id: Mapped[int] = mapped_column(BigId)
    invoice_id: Mapped[int] = mapped_column(BigId)
    amount: Mapped[Money]
    # What that was in the company's currency: on the document settled, and on the
    # credit it was taken from. They differ when the two were booked at different rates.
    base_amount: Mapped[Money] = mapped_column(default=Decimal(0))
    credit_base_amount: Mapped[Money] = mapped_column(default=Decimal(0))
    allocated_on: Mapped[date] = mapped_column(Date)


class QuotationStatus(enum.StrEnum):
    DRAFT = "draft"
    SENT = "sent"  # numbered and with the customer; waiting for an answer
    ACCEPTED = "accepted"
    DECLINED = "declined"


class Quotation(IdMixin, CompanyScoped, Base):
    """A price offered to a customer. It posts nothing to the ledger.

    A draft can be edited and deleted. Sending gives it the next number. Once the
    customer agrees it is turned into a draft invoice with the same lines.
    """

    __tablename__ = "quotations"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "company_id", "number"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            ondelete="RESTRICT",
        ),
        Index("ix_quotations_tenant_id_customer_id", "tenant_id", "customer_id"),
    )

    customer_id: Mapped[int] = mapped_column(BigId)
    number: Mapped[int | None] = mapped_column(BigId)
    status: Mapped[QuotationStatus] = mapped_column(
        str_enum(QuotationStatus), default=QuotationStatus.DRAFT
    )
    quotation_date: Mapped[date] = mapped_column(Date)
    # The last day the prices hold.
    valid_until: Mapped[date | None] = mapped_column(Date)
    reference: Mapped[str | None] = mapped_column(String(100))
    notes: Mapped[str | None] = mapped_column(String(1000))
    prices_include_tax: Mapped[bool] = mapped_column(default=False)
    subtotal: Mapped[Money] = mapped_column(default=Decimal(0))
    tax_total: Mapped[Money] = mapped_column(default=Decimal(0))
    total: Mapped[Money] = mapped_column(default=Decimal(0))
    # The invoice made from this quotation. Not a foreign key: a draft invoice can be
    # deleted, and the quotation is then open again.
    invoice_id: Mapped[int | None] = mapped_column(BigId)
    created_by_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow_seconds)
    sent_at: Mapped[datetime | None] = mapped_column(UtcDateTime)

    lines: Mapped[list["QuotationLine"]] = relationship(
        primaryjoin="QuotationLine.quotation_id == Quotation.id",
        foreign_keys="QuotationLine.quotation_id",
        order_by="QuotationLine.line_no",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class QuotationLine(IdMixin, CompanyScoped, Base):
    __tablename__ = "quotation_lines"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "quotation_id", "line_no"),
        ForeignKeyConstraint(
            ["tenant_id", "quotation_id"],
            ["quotations.tenant_id", "quotations.id"],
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

    quotation_id: Mapped[int] = mapped_column(BigId)
    line_no: Mapped[int]
    description: Mapped[str] = mapped_column(String(255))
    quantity: Mapped[Decimal] = mapped_column(Numeric(19, 4))
    unit_price: Mapped[Money]
    account_id: Mapped[int] = mapped_column(BigId)
    tax_rate_id: Mapped[int | None] = mapped_column(BigId)
    item_id: Mapped[int | None] = mapped_column(BigId)
    tax_percent: Mapped[Decimal] = mapped_column(Numeric(7, 4), default=Decimal(0))
    amount: Mapped[Money]
    tax_amount: Mapped[Money] = mapped_column(default=Decimal(0))
