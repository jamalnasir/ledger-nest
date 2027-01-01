from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.ledger.schemas import MoneyOut

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Optional100 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)]
Optional50 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=50)]
Description = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]
# Signed: positive for money in, negative for money out.
SignedAmount = Annotated[Decimal, Field(max_digits=19, decimal_places=4)]

DateFormat = Literal["iso", "dmy", "mdy"]


class BankAccountIn(BaseModel):
    name: Name
    # The asset account of the ledger that holds this bank account's balance.
    account_id: int
    bank_name: Optional100 | None = None
    account_number: Optional50 | None = None
    is_active: bool = True


class BankAccountOut(BaseModel):
    id: int
    name: str
    account_id: int
    account_code: str
    account_name: str
    bank_name: str | None
    account_number: str | None
    is_active: bool
    # From all posted journal entries.
    ledger_balance: MoneyOut
    # The sum of all statement lines.
    statement_balance: MoneyOut
    unmatched_lines: int
    # Statement lines on or before this date are locked by a finished reconciliation.
    reconciled_to: date | None


class StatementLineIn(BaseModel):
    line_date: date
    description: Description
    reference: Optional100 | None = None
    amount: SignedAmount


class StatementImportIn(BaseModel):
    # The text of a CSV file with a header row.
    csv_text: str = Field(min_length=1, max_length=2_000_000)
    # How dates are written in the file: 2027-01-31, 31/01/2027 or 01/31/2027.
    date_format: DateFormat = "iso"


class StatementImportOut(BaseModel):
    imported: int
    # Lines that were already there from an earlier import.
    duplicates: int
    # Lines dated in a reconciled stretch, which cannot be added to.
    locked: int


class MatchedEntryOut(BaseModel):
    journal_line_id: int
    entry_id: int
    entry_number: int | None
    entry_date: date
    description: str


class StatementLineOut(BaseModel):
    id: int
    line_date: date
    description: str
    reference: str | None
    amount: MoneyOut
    locked: bool
    match: MatchedEntryOut | None


class StatementPageOut(BaseModel):
    items: list[StatementLineOut]
    total: int


class MatchIn(BaseModel):
    journal_line_id: int


class CreateEntryIn(BaseModel):
    # The other side of the entry, such as bank charges or interest income.
    account_id: int
    description: Description | None = None


class LedgerItemOut(BaseModel):
    journal_line_id: int
    entry_id: int
    entry_number: int | None
    entry_date: date
    description: str
    # Positive for money in, negative for money out.
    amount: MoneyOut


class ReconciliationReportOut(BaseModel):
    as_of: date
    statement_balance: MoneyOut
    ledger_balance: MoneyOut
    # In the books on or before the date, but not on the statement by then.
    outstanding: list[LedgerItemOut]
    outstanding_total: MoneyOut
    # On the statement on or before the date, but not in the books by then.
    not_in_ledger: list[StatementLineOut]
    not_in_ledger_total: MoneyOut
    # Statement lines on or before the date that are matched to nothing.
    unmatched_count: int


class ReconciliationIn(BaseModel):
    statement_date: date
    # The closing balance printed on the statement.
    statement_balance: SignedAmount


class ReconciliationOut(BaseModel):
    id: int
    statement_date: date
    statement_balance: MoneyOut
    ledger_balance: MoneyOut
    outstanding_total: MoneyOut
    finished_at: datetime
