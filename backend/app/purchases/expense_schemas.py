from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from app.ledger.schemas import MoneyOut
from app.purchases.models import ExpenseStatus
from app.purchases.schemas import Notes, PositiveAmount, Reference


class ExpenseLineIn(BaseModel):
    description: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)
    ]
    # The expense or asset account.
    account_id: int
    # What was paid for this line: with tax when the expense says prices include tax.
    amount: PositiveAmount
    tax_rate_id: int | None = None


class ExpenseIn(BaseModel):
    expense_date: date
    # The bank, cash or card account the money came out of.
    paid_from_account_id: int
    # A vendor on file, or just a name, or neither.
    vendor_id: int | None = None
    payee: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = None
    reference: Reference | None = None
    notes: Notes | None = None
    branch_id: int | None = None
    department_id: int | None = None
    # The project this belongs to, if any.
    project_id: int | None = None
    # Receipts usually show what was paid, tax and all.
    prices_include_tax: bool = True
    lines: list[ExpenseLineIn] = Field(min_length=1, max_length=100)


class VoidExpenseIn(BaseModel):
    # The date of the reversing journal entry; it must fall in an open period.
    entry_date: date


class ExpenseLineOut(BaseModel):
    id: int
    line_no: int
    description: str
    account_id: int
    tax_rate_id: int | None
    tax_percent: MoneyOut
    amount: MoneyOut
    tax_amount: MoneyOut
    reverse_tax_amount: MoneyOut = Decimal(0)


class ExpenseSummaryOut(BaseModel):
    id: int
    number: int
    status: ExpenseStatus
    expense_date: date
    paid_from_account_id: int
    paid_from_account_name: str
    vendor_id: int | None
    # The vendor's name, or the name typed in.
    payee: str | None
    reference: str | None
    subtotal: MoneyOut
    tax_total: MoneyOut
    # What left the account.
    total: MoneyOut


class ExpenseOut(ExpenseSummaryOut):
    notes: str | None
    branch_id: int | None
    department_id: int | None
    project_id: int | None = None
    prices_include_tax: bool
    reverse_tax_total: MoneyOut
    journal_entry_id: int | None
    created_at: datetime
    voided_at: datetime | None
    lines: list[ExpenseLineOut]


class ExpensePageOut(BaseModel):
    items: list[ExpenseSummaryOut]
    total: int
