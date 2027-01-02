from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Self

from pydantic import BaseModel, EmailStr, Field, StringConstraints, model_validator

from app.ledger.schemas import Amount, MoneyOut, Name, RateOut
from app.sales.models import InvoiceKind, InvoiceStatus, PaymentStatus, TaxKind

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
    country: Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")] | None = None
    payment_terms_days: int = Field(default=30, ge=0, le=365)
    is_active: bool = True


class CustomerOut(BaseModel):
    id: int
    name: str
    email: str | None
    phone: str | None
    address: str | None
    tax_number: str | None
    country: str | None = None
    payment_terms_days: int
    is_active: bool
    # What the customer still owes on posted invoices.
    balance: MoneyOut


# --- Tax rates and settings ----------------------------------------------------------


class TaxRateIn(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    # Ignored for a group: its percentage is the sum of its components.
    rate: Percent = Decimal(0)
    kind: TaxKind = TaxKind.STANDARD
    # The liability account that holds the tax collected.
    account_id: int
    # Where tax paid on purchases goes. Left out: the same account.
    purchase_account_id: int | None = None
    # The share of tax paid on purchases that can be claimed back.
    recoverable_percent: Percent = Decimal(100)
    # Other rates this one is made of, charged together. Empty for a single tax.
    component_ids: list[int] = Field(default_factory=list, max_length=10)
    is_active: bool = True

    @model_validator(mode="after")
    def _kind_fits_rate(self) -> Self:
        no_tax = (TaxKind.ZERO, TaxKind.EXEMPT, TaxKind.OUT_OF_SCOPE)
        if self.kind in no_tax and self.rate:
            raise ValueError("A zero-rated, exempt or out-of-scope rate is 0%")
        if self.component_ids and self.kind is not TaxKind.STANDARD:
            raise ValueError("Only a standard rate can be a group")
        if len(set(self.component_ids)) != len(self.component_ids):
            raise ValueError("A component is listed twice")
        return self


class TaxRateOut(BaseModel):
    id: int
    name: str
    rate: MoneyOut
    kind: TaxKind
    account_id: int
    purchase_account_id: int | None
    recoverable_percent: MoneyOut
    component_ids: list[int]
    # Used on an invoice or a bill: its percentage, kind and components are then fixed.
    in_use: bool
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
    # The product or service the line was filled in from.
    item_id: int | None = None
    # Where a stock item is taken from. Left out: the default warehouse.
    warehouse_id: int | None = None


class InvoiceIn(BaseModel):
    customer_id: int
    invoice_date: date
    # Left out: the invoice date plus the customer's payment terms.
    due_date: date | None = None
    reference: Reference | None = None
    notes: Notes | None = None
    # Optional tags for reports; they go on every line of the journal entry.
    branch_id: int | None = None
    department_id: int | None = None
    # The project this belongs to, if any.
    project_id: int | None = None
    # The unit prices already contain the tax.
    prices_include_tax: bool = False
    # For a document in another currency than the company's: the currency of every amount
    # on it, and what one unit of it is worth in the company's currency.
    currency: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")] | None = None
    exchange_rate: Annotated[Decimal, Field(gt=0, max_digits=18, decimal_places=8)] | None = None
    lines: list[InvoiceLineIn] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def _due_on_or_after_invoice_date(self) -> Self:
        if self.due_date is not None and self.due_date < self.invoice_date:
            raise ValueError("The due date is before the invoice date")
        return self


class InvoiceCreateIn(InvoiceIn):
    # An invoice, or a credit note. It cannot be changed afterwards.
    kind: InvoiceKind = InvoiceKind.INVOICE
    # Post the invoice straight away, in the same transaction that creates it.
    post: bool = False


class SendIn(BaseModel):
    # Left out: the customer's email address.
    to: EmailStr | None = None
    # Added above the standard text of the email.
    message: Annotated[str, StringConstraints(strip_whitespace=True, max_length=2000)] | None = None


class SendOut(BaseModel):
    to: str
    # False when the server only writes emails to its log (MAIL_BACKEND=log).
    delivery_configured: bool
    invoice: "InvoiceOut"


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
    item_id: int | None = None
    warehouse_id: int | None = None
    tax_percent: MoneyOut
    amount: MoneyOut
    tax_amount: MoneyOut


class InvoiceSummaryOut(BaseModel):
    id: int
    kind: InvoiceKind
    number: int | None
    status: InvoiceStatus
    customer_id: int
    customer_name: str
    invoice_date: date
    due_date: date
    reference: str | None
    branch_id: int | None
    department_id: int | None
    project_id: int | None = None
    prices_include_tax: bool
    subtotal: MoneyOut
    tax_total: MoneyOut
    total: MoneyOut
    # None: the company's own currency. Otherwise every amount here is in this currency.
    currency: str | None = None
    exchange_rate: RateOut | None = None
    # The total in the company's currency.
    base_total: MoneyOut = Decimal(0)
    amount_paid: MoneyOut
    # For an invoice: credit notes applied to it. For a credit note: how much of it has
    # been applied to invoices.
    amount_credited: MoneyOut
    # For an invoice: what is still owed. For a credit note: the credit not yet applied.
    # Zero for a draft or a void document.
    balance: MoneyOut


class InvoicePaymentOut(BaseModel):
    payment_id: int
    number: int
    payment_date: date
    amount: MoneyOut


class InvoiceCreditOut(BaseModel):
    # On an invoice: the credit note applied to it. On a credit note: the invoice settled.
    invoice_id: int
    number: int | None
    allocated_on: date
    amount: MoneyOut


class InvoiceOut(InvoiceSummaryOut):
    notes: str | None
    journal_entry_id: int | None
    created_at: datetime
    posted_at: datetime | None
    voided_at: datetime | None
    # When it was last emailed to the customer.
    sent_at: datetime | None
    lines: list[InvoiceLineOut]
    payments: list[InvoicePaymentOut]
    credits: list[InvoiceCreditOut]


class InvoicePageOut(BaseModel):
    items: list[InvoiceSummaryOut]
    total: int


# --- Payments received ---------------------------------------------------------------


class AllocationIn(BaseModel):
    invoice_id: int
    amount: PositiveAmount


def _check_distinct(allocations: list[AllocationIn]) -> None:
    invoice_ids = [allocation.invoice_id for allocation in allocations]
    if len(set(invoice_ids)) != len(invoice_ids):
        raise ValueError("An invoice appears twice")


class PaymentIn(BaseModel):
    customer_id: int
    payment_date: date
    amount: PositiveAmount
    # For a document in another currency than the company's: the currency of every amount
    # on it, and what one unit of it is worth in the company's currency.
    currency: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")] | None = None
    exchange_rate: Annotated[Decimal, Field(gt=0, max_digits=18, decimal_places=8)] | None = None
    # The bank or cash account the money went into.
    deposit_account_id: int
    reference: Reference | None = None
    notes: Notes | None = None
    # What is not put against an invoice stays on the customer's account as credit.
    allocations: list[AllocationIn] = Field(default_factory=list, max_length=200)

    @model_validator(mode="after")
    def _not_over_allocated(self) -> Self:
        _check_distinct(self.allocations)
        if sum(allocation.amount for allocation in self.allocations) > self.amount:
            raise ValueError("The amounts against the invoices add up to more than the payment")
        return self


class ApplyIn(BaseModel):
    """Puts credit, from a credit note or an earlier payment, against invoices."""

    allocations: list[AllocationIn] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def _distinct(self) -> Self:
        _check_distinct(self.allocations)
        return self


class UnapplyIn(BaseModel):
    invoice_id: int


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
    # None: the company's own currency. Otherwise every amount here is in this currency.
    currency: str | None = None
    exchange_rate: RateOut | None = None
    # The part not put against any invoice: credit on the customer's account.
    unallocated: MoneyOut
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


# --- Customer statement --------------------------------------------------------------


class CustomerStatementLineOut(BaseModel):
    line_date: date
    # "invoice", "credit_note" or "payment".
    kind: str
    document_id: int
    number: int
    reference: str | None
    # Positive adds to what the customer owes; negative takes away.
    amount: MoneyOut
    balance: MoneyOut


class CustomerStatementOut(BaseModel):
    customer_id: int
    customer_name: str
    # The currency of every amount here, and the currencies this customer has documents
    # in: a statement covers one currency at a time.
    currency: str
    currencies: list[str]
    date_from: date
    date_to: date
    opening_balance: MoneyOut
    lines: list[CustomerStatementLineOut]
    closing_balance: MoneyOut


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
    # Credit notes and payments not yet applied to an invoice. It reduces the total.
    credit: MoneyOut
    total: MoneyOut


class AgedReceivablesOut(BaseModel):
    as_of: date
    rows: list[AgedRowOut]
    totals: AgedRowOut
