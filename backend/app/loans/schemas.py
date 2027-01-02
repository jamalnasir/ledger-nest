from datetime import date
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from app.ledger.schemas import MoneyOut

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


class LoanIn(BaseModel):
    name: Name
    lender: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None
    principal: Annotated[Decimal, Field(gt=0, max_digits=19, decimal_places=4)]
    annual_rate: Annotated[Decimal, Field(ge=0, le=100, max_digits=7, decimal_places=4)] = Decimal(
        0
    )
    term_months: Annotated[int, Field(ge=1, le=600)]
    start_date: date
    liability_account_id: int
    interest_account_id: int
    # Given: the money received is posted to this bank account. Left out: nothing is
    # posted, for a loan that is already in the books.
    deposit_account_id: int | None = None


class InstalmentOut(BaseModel):
    instalment: int
    due_date: date
    payment: MoneyOut
    principal: MoneyOut
    interest: MoneyOut
    # What is owed after it.
    balance: MoneyOut
    # Set once it has been paid.
    paid_on: date | None
    payment_id: int | None
    journal_entry_id: int | None


class LoanSummaryOut(BaseModel):
    id: int
    name: str
    lender: str | None
    principal: MoneyOut
    annual_rate: MoneyOut
    term_months: int
    start_date: date
    liability_account_id: int
    interest_account_id: int
    receipt_entry_id: int | None
    # What is still owed, and how many instalments have been paid.
    outstanding: MoneyOut
    paid_instalments: int
    next_due: date | None


class LoanOut(LoanSummaryOut):
    schedule: list[InstalmentOut]
    total_interest: MoneyOut


class LoanPaymentIn(BaseModel):
    payment_date: date
    paid_from_account_id: int


class VoidIn(BaseModel):
    entry_date: date
