from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Self

from pydantic import BaseModel, EmailStr, Field, StringConstraints, model_validator

from app.ledger.schemas import Amount, MoneyOut, Name
from app.purchases.models import BillStatus, PaymentStatus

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
    payment_terms_days: int = Field(default=30, ge=0, le=365)
    is_active: bool = True


class VendorOut(BaseModel):
    id: int
    name: str
    email: str | None
    phone: str | None
    address: str | None
    tax_number: str | None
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


class BillIn(BaseModel):
    vendor_id: int
    bill_date: date
    # Left out: the bill date plus the vendor's payment terms.
    due_date: date | None = None
    reference: Reference | None = None
    notes: Notes | None = None
    lines: list[BillLineIn] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def _due_on_or_after_bill_date(self) -> Self:
        if self.due_date is not None and self.due_date < self.bill_date:
            raise ValueError("The due date is before the bill date")
        return self


class BillCreateIn(BillIn):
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
    tax_percent: MoneyOut
    amount: MoneyOut
    tax_amount: MoneyOut


class BillSummaryOut(BaseModel):
    id: int
    number: int | None
    status: BillStatus
    vendor_id: int
    vendor_name: str
    bill_date: date
    due_date: date
    reference: str | None
    subtotal: MoneyOut
    tax_total: MoneyOut
    total: MoneyOut
    amount_paid: MoneyOut
    # What is still owed: zero for a draft or a void bill.
    balance: MoneyOut


class BillPaymentOut(BaseModel):
    payment_id: int
    number: int
    payment_date: date
    amount: MoneyOut


class BillOut(BillSummaryOut):
    notes: str | None
    journal_entry_id: int | None
    created_at: datetime
    posted_at: datetime | None
    voided_at: datetime | None
    lines: list[BillLineOut]
    payments: list[BillPaymentOut]


class BillPageOut(BaseModel):
    items: list[BillSummaryOut]
    total: int


# --- Payments made -------------------------------------------------------------------


class AllocationIn(BaseModel):
    bill_id: int
    amount: PositiveAmount


class PaymentIn(BaseModel):
    vendor_id: int
    payment_date: date
    amount: PositiveAmount
    # The bank or cash account the money came out of.
    payment_account_id: int
    reference: Reference | None = None
    notes: Notes | None = None
    allocations: list[AllocationIn] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def _fully_allocated(self) -> Self:
        bill_ids = [allocation.bill_id for allocation in self.allocations]
        if len(set(bill_ids)) != len(bill_ids):
            raise ValueError("A bill appears twice in the payment")
        if sum(allocation.amount for allocation in self.allocations) != self.amount:
            raise ValueError("The amounts against the bills must add up to the payment")
        return self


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
    total: MoneyOut


class AgedPayablesOut(BaseModel):
    as_of: date
    rows: list[AgedRowOut]
    totals: AgedRowOut
