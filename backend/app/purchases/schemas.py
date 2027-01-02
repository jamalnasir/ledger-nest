from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Self

from pydantic import BaseModel, EmailStr, Field, StringConstraints, model_validator

from app.ledger.schemas import Amount, MoneyOut, Name, RateOut
from app.purchases.models import BillKind, BillStatus, PaymentStatus

Reference = Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)]
Notes = Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)]
Short = Annotated[str, StringConstraints(strip_whitespace=True, max_length=50)]
Address = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]
PositiveAmount = Annotated[Decimal, Field(gt=0, max_digits=19, decimal_places=4)]


# --- Vendors -----------------------------------------------------------------------


class VendorIn(BaseModel):
    name: Name
    email: EmailStr | None = None
    phone: Short | None = None
    address: Address | None = None
    tax_number: Short | None = None
    country: Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")] | None = None
    payment_terms_days: int = Field(default=30, ge=0, le=365)
    is_active: bool = True


class VendorOut(BaseModel):
    id: int
    name: str
    email: str | None
    phone: str | None
    address: str | None
    tax_number: str | None
    country: str | None = None
    payment_terms_days: int
    is_active: bool
    # What is still owed to the vendor on posted bills.
    balance: MoneyOut


# --- Settings -----------------------------------------------------------------------


class PurchaseSettingsIn(BaseModel):
    payable_account_id: int


class PurchaseSettingsOut(BaseModel):
    # None when no account is chosen and the default chart's payables account is gone.
    payable_account_id: int | None


# --- Bills ------------------------------------------------------------------------


class BillLineIn(BaseModel):
    description: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)
    ]
    quantity: PositiveAmount = Decimal(1)
    unit_price: Amount
    account_id: int
    tax_rate_id: int | None = None
    # The product or service the line was filled in from.
    item_id: int | None = None
    # Where a stock item is put. Left out: the default warehouse.
    warehouse_id: int | None = None


class BillIn(BaseModel):
    vendor_id: int
    bill_date: date
    # Left out: the bill date plus the vendor's payment terms.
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
    lines: list[BillLineIn] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def _due_on_or_after_bill_date(self) -> Self:
        if self.due_date is not None and self.due_date < self.bill_date:
            raise ValueError("The due date is before the bill date")
        return self


class BillCreateIn(BillIn):
    # A bill, or a vendor credit. It cannot be changed afterwards.
    kind: BillKind = BillKind.BILL
    # Post the bill straight away, in the same transaction that creates it.
    post: bool = False


class VoidIn(BaseModel):
    # The date of the reversing journal entry; it must fall in an open period.
    entry_date: date


class BillLineOut(BaseModel):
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
    # Tax the company accounts for itself on a reverse-charge line; not in the total.
    reverse_tax_amount: MoneyOut = Decimal(0)


class BillSummaryOut(BaseModel):
    id: int
    kind: BillKind
    number: int | None
    status: BillStatus
    vendor_id: int
    vendor_name: str
    bill_date: date
    due_date: date
    reference: str | None
    branch_id: int | None
    department_id: int | None
    project_id: int | None = None
    prices_include_tax: bool
    reverse_tax_total: MoneyOut
    subtotal: MoneyOut
    tax_total: MoneyOut
    total: MoneyOut
    # None: the company's own currency. Otherwise every amount here is in this currency.
    currency: str | None = None
    exchange_rate: RateOut | None = None
    # The total in the company's currency.
    base_total: MoneyOut = Decimal(0)
    amount_paid: MoneyOut
    # For a bill: vendor credits applied to it. For a vendor credit: how much of it has
    # been applied to bills.
    amount_credited: MoneyOut
    # For a bill: what is still owed. For a vendor credit: the credit not yet applied.
    # Zero for a draft or a void document.
    balance: MoneyOut


class BillPaymentOut(BaseModel):
    payment_id: int
    number: int
    payment_date: date
    amount: MoneyOut


class BillCreditOut(BaseModel):
    # On a bill: the vendor credit applied to it. On a vendor credit: the bill settled.
    bill_id: int
    number: int | None
    allocated_on: date
    amount: MoneyOut


class BillOut(BillSummaryOut):
    notes: str | None
    journal_entry_id: int | None
    created_at: datetime
    posted_at: datetime | None
    voided_at: datetime | None
    lines: list[BillLineOut]
    payments: list[BillPaymentOut]
    credits: list[BillCreditOut]


class BillPageOut(BaseModel):
    items: list[BillSummaryOut]
    total: int


# --- Payments made -------------------------------------------------------------------


class AllocationIn(BaseModel):
    bill_id: int
    amount: PositiveAmount


def _check_distinct(allocations: list[AllocationIn]) -> None:
    bill_ids = [allocation.bill_id for allocation in allocations]
    if len(set(bill_ids)) != len(bill_ids):
        raise ValueError("A bill appears twice")


class PaymentIn(BaseModel):
    vendor_id: int
    payment_date: date
    amount: PositiveAmount
    # For a document in another currency than the company's: the currency of every amount
    # on it, and what one unit of it is worth in the company's currency.
    currency: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")] | None = None
    exchange_rate: Annotated[Decimal, Field(gt=0, max_digits=18, decimal_places=8)] | None = None
    # The bank or cash account the money came out of.
    payment_account_id: int
    reference: Reference | None = None
    notes: Notes | None = None
    # What is not put against a bill stays with the vendor as credit: a prepayment.
    allocations: list[AllocationIn] = Field(default_factory=list, max_length=200)

    @model_validator(mode="after")
    def _not_over_allocated(self) -> Self:
        _check_distinct(self.allocations)
        if sum(allocation.amount for allocation in self.allocations) > self.amount:
            raise ValueError("The amounts against the bills add up to more than the payment")
        return self


class ApplyIn(BaseModel):
    """Puts credit, from a vendor credit or an earlier payment, against bills."""

    allocations: list[AllocationIn] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def _distinct(self) -> Self:
        _check_distinct(self.allocations)
        return self


class UnapplyIn(BaseModel):
    bill_id: int


class AllocationOut(BaseModel):
    bill_id: int
    bill_number: int | None
    amount: MoneyOut


class PaymentSummaryOut(BaseModel):
    id: int
    number: int
    status: PaymentStatus
    vendor_id: int
    vendor_name: str
    payment_date: date
    amount: MoneyOut
    # None: the company's own currency. Otherwise every amount here is in this currency.
    currency: str | None = None
    exchange_rate: RateOut | None = None
    # The part not put against any bill: credit with the vendor.
    unallocated: MoneyOut
    reference: str | None


class PaymentOut(PaymentSummaryOut):
    payment_account_id: int
    payment_account_name: str
    notes: str | None
    journal_entry_id: int | None
    created_at: datetime
    voided_at: datetime | None
    allocations: list[AllocationOut]


class PaymentPageOut(BaseModel):
    items: list[PaymentSummaryOut]
    total: int


# --- Aged payables ----------------------------------------------------------------


class AgedRowOut(BaseModel):
    vendor_id: int
    vendor_name: str
    # Not yet due.
    current: MoneyOut
    days_1_30: MoneyOut
    days_31_60: MoneyOut
    days_61_90: MoneyOut
    over_90: MoneyOut
    # Vendor credits and payments not yet applied to a bill. It reduces the total.
    credit: MoneyOut
    total: MoneyOut


class AgedPayablesOut(BaseModel):
    as_of: date
    rows: list[AgedRowOut]
    totals: AgedRowOut
