from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Self

from pydantic import BaseModel, EmailStr, Field, StringConstraints, model_validator

from app.ledger.schemas import Amount, MoneyOut, Name
from app.sales.models import InvoiceStatus, PaymentStatus

Reference = Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)]
Notes = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]
Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=50)]
Address = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
PositiveAmount = Annotated[Decimal, Field(gt=0, max_digits=19, decimal_places=4)]
Percent = Annotated[Decimal, Field(ge=0, le=100, max_digits=7, decimal_places=4)]


# --- Customers -----------------------------------------------------------------------


class CustomerIn(BaseModel):
    name: Name
    email: EmailStr | None = None
    phone: Short | None = None
    address: Address | None = None
    tax_number: Short | None = None
    payment_terms_days: int = Field(default=30, ge=0, le=365)
    is_active: bool = True


class CustomerOut(BaseModel):
    id: int
    name: str
    email: str | None
    phone: str | None
    address: str | None
    tax_number: str | None
    payment_terms_days: int
    is_active: bool
    # What the customer still owes on posted invoices.
    balance: MoneyOut


# --- Tax rates and settings ----------------------------------------------------------


class TaxRateIn(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    rate: Percent
    # The liability account that holds the tax collected.
    account_id: int
    is_active: bool = True


class TaxRateOut(BaseModel):
    id: int
    name: str
    rate: MoneyOut
    account_id: int
    is_active: bool


class SalesSettingsIn(BaseModel):
    receivable_account_id: int


class SalesSettingsOut(BaseModel):
    # None when no account is chosen and the default chart's receivables account is gone.
    receivable_account_id: int | None


# --- Invoices ------------------------------------------------------------------------


class InvoiceLineIn(BaseModel):
    description: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)
    ]
    quantity: PositiveAmount = Decimal(1)
    unit_price: Amount
    account_id: int
    tax_rate_id: int | None = None


class InvoiceIn(BaseModel):
    customer_id: int
    invoice_date: date
    # Left out: the invoice date plus the customer's payment terms.
    due_date: date | None = None
    reference: Reference | None = None
    notes: Notes | None = None
    lines: list[InvoiceLineIn] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def _due_on_or_after_invoice_date(self) -> Self:
        if self.due_date is not None and self.due_date < self.invoice_date:
            raise ValueError("The due date is before the invoice date")
        return self


class InvoiceCreateIn(InvoiceIn):
    # Post the invoice straight away, in the same transaction that creates it.
    post: bool = False


class VoidIn(BaseModel):
    # The date of the reversing journal entry; it must fall in an open period.
    entry_date: date


class InvoiceLineOut(BaseModel):
    id: int
    line_no: int
    description: str
    quantity: MoneyOut
    unit_price: MoneyOut
    account_id: int
    tax_rate_id: int | None
    tax_percent: MoneyOut
    amount: MoneyOut
    tax_amount: MoneyOut


class InvoiceSummaryOut(BaseModel):
    id: int
    number: int | None
    status: InvoiceStatus
    customer_id: int
    customer_name: str
    invoice_date: date
    due_date: date
    reference: str | None
    subtotal: MoneyOut
    tax_total: MoneyOut
    total: MoneyOut
    amount_paid: MoneyOut
    # What is still owed: zero for a draft or a void invoice.
    balance: MoneyOut


class InvoicePaymentOut(BaseModel):
    payment_id: int
    number: int
    payment_date: date
    amount: MoneyOut


class InvoiceOut(InvoiceSummaryOut):
    notes: str | None
    journal_entry_id: int | None
    created_at: datetime
    posted_at: datetime | None
    voided_at: datetime | None
    lines: list[InvoiceLineOut]
    payments: list[InvoicePaymentOut]


class InvoicePageOut(BaseModel):
    items: list[InvoiceSummaryOut]
    total: int


# --- Payments received ---------------------------------------------------------------


class AllocationIn(BaseModel):
    invoice_id: int
    amount: PositiveAmount


class PaymentIn(BaseModel):
    customer_id: int
    payment_date: date
    amount: PositiveAmount
    # The bank or cash account the money went into.
    deposit_account_id: int
    reference: Reference | None = None
    notes: Notes | None = None
    allocations: list[AllocationIn] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def _fully_allocated(self) -> Self:
        invoice_ids = [allocation.invoice_id for allocation in self.allocations]
        if len(set(invoice_ids)) != len(invoice_ids):
            raise ValueError("An invoice appears twice in the payment")
        if sum(allocation.amount for allocation in self.allocations) != self.amount:
            raise ValueError("The amounts against the invoices must add up to the payment")
        return self


class AllocationOut(BaseModel):
    invoice_id: int
    invoice_number: int | None
    amount: MoneyOut


class PaymentSummaryOut(BaseModel):
    id: int
    number: int
    status: PaymentStatus
    customer_id: int
    customer_name: str
    payment_date: date
    amount: MoneyOut
    reference: str | None


class PaymentOut(PaymentSummaryOut):
    deposit_account_id: int
    deposit_account_name: str
    notes: str | None
    journal_entry_id: int | None
    created_at: datetime
    voided_at: datetime | None
    allocations: list[AllocationOut]


class PaymentPageOut(BaseModel):
    items: list[PaymentSummaryOut]
    total: int


# --- Aged receivables ----------------------------------------------------------------


class AgedRowOut(BaseModel):
    customer_id: int
    customer_name: str
    # Not yet due.
    current: MoneyOut
    days_1_30: MoneyOut
    days_31_60: MoneyOut
    days_61_90: MoneyOut
    over_90: MoneyOut
    total: MoneyOut


class AgedReceivablesOut(BaseModel):
    as_of: date
    rows: list[AgedRowOut]
    totals: AgedRowOut
