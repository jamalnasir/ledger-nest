from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Self

from pydantic import BaseModel, Field, PlainSerializer, StringConstraints, model_validator

from app.ledger.models import AccountType, CashFlowSection, EntryStatus, PeriodStatus

# Amounts are DECIMAL(19, 4) and travel as strings in JSON, so they are never rounded
# through a binary float.
Amount = Annotated[Decimal, Field(ge=0, max_digits=19, decimal_places=4)]
# Amounts going out always carry four decimal places, whatever the database returned.
MoneyOut = Annotated[Decimal, PlainSerializer(lambda value: f"{value:.4f}", return_type=str)]

# Exchange rates go out without trailing zeros: "1.0837", not "1.08370000".
RateOut = Annotated[
    Decimal, PlainSerializer(lambda value: format(value.normalize(), "f"), return_type=str)
]

AccountCode = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=20, pattern=r"^[\w.\-]+$"),
]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Text500 = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=500)]
OptionalText = Annotated[str, StringConstraints(strip_whitespace=True, max_length=255)]


# --- Accounts ------------------------------------------------------------------------


class AccountOut(BaseModel):
    id: int
    code: str
    name: str
    type: AccountType
    parent_id: int | None
    is_active: bool
    # Where the account goes on the cash flow statement; None is the default for its type.
    cash_flow: CashFlowSection | None
    # Left out of consolidation: a balance or trade with another company of the group.
    is_intercompany: bool = False


class AccountCreateIn(BaseModel):
    code: AccountCode
    name: Name
    type: AccountType
    parent_id: int | None = None
    cash_flow: CashFlowSection | None = None
    is_intercompany: bool = False


class AccountUpdateIn(BaseModel):
    code: AccountCode
    name: Name
    parent_id: int | None = None
    is_active: bool = True
    cash_flow: CashFlowSection | None = None
    is_intercompany: bool = False


# --- Branches and departments --------------------------------------------------------


class DimensionIn(BaseModel):
    code: AccountCode
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    is_active: bool = True


class DimensionOut(BaseModel):
    id: int
    code: str
    name: str
    is_active: bool


# --- Document numbers ----------------------------------------------------------------


class NumberingIn(BaseModel):
    name: str
    # Letters and digits before the number; empty for a bare number.
    prefix: Annotated[
        str, StringConstraints(strip_whitespace=True, pattern=r"^[A-Za-z0-9/]{0,10}$")
    ]
    # The number is filled with zeros to at least this many digits.
    padding: Annotated[int, Field(ge=1, le=10)]
    # Left out: unchanged. It can only go up.
    next_number: Annotated[int, Field(ge=1, le=999_999_999)] | None = None


class NumberingOut(BaseModel):
    name: str
    label: str
    prefix: str
    padding: int
    next_number: int
    # What the next document will be called.
    example: str


# --- Financial years and periods -----------------------------------------------------


class PeriodOut(BaseModel):
    id: int
    name: str
    start_date: date
    end_date: date
    status: PeriodStatus


class FiscalYearOut(BaseModel):
    id: int
    name: str
    start_date: date
    end_date: date
    closed: bool
    # The entry that moved the year's profit or loss to retained earnings, if there was one.
    closing_entry_id: int | None
    periods: list[PeriodOut]


class FiscalYearCloseIn(BaseModel):
    # The equity account that receives the year's profit or loss.
    retained_earnings_account_id: int


class FiscalYearCreateIn(BaseModel):
    start_date: date
    name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=50)] | None = None


# --- Journal entries -----------------------------------------------------------------


class JournalLineIn(BaseModel):
    account_id: int
    description: OptionalText | None = None
    debit: Amount = Decimal(0)
    credit: Amount = Decimal(0)
    branch_id: int | None = None
    department_id: int | None = None

    @model_validator(mode="after")
    def _one_sided(self) -> Self:
        if (self.debit > 0) == (self.credit > 0):
            raise ValueError("Each line needs either a debit or a credit, not both")
        return self


class JournalEntryIn(BaseModel):
    entry_date: date
    description: Text500
    reference: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] | None = (
        None
    )
    # For an entry in another currency than the organisation's: the currency of the
    # amounts on the lines, and what one unit of it is worth in the organisation's currency.
    currency: Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")] | None = None
    exchange_rate: Annotated[Decimal, Field(gt=0, max_digits=18, decimal_places=8)] | None = None
    lines: list[JournalLineIn] = Field(min_length=1, max_length=500)


class JournalEntryCreateIn(JournalEntryIn):
    # Post the entry straight away, in the same transaction that creates it.
    post: bool = False


class ReverseIn(BaseModel):
    # The date of the reversal; it must fall in an open period.
    entry_date: date
    description: Text500 | None = None


class JournalLineOut(BaseModel):
    id: int
    line_no: int
    account_id: int
    account_code: str
    account_name: str
    description: str | None
    debit: MoneyOut
    credit: MoneyOut
    # In the entry's own currency; zero unless the entry is in a foreign currency.
    foreign_debit: MoneyOut
    foreign_credit: MoneyOut
    branch_id: int | None
    department_id: int | None


class JournalEntrySummaryOut(BaseModel):
    id: int
    number: int | None
    status: EntryStatus
    entry_date: date
    description: str
    reference: str | None
    total: MoneyOut
    reverses_id: int | None
    reversed_by_id: int | None
    # A year-end closing entry, or the entry that undoes one.
    is_closing: bool
    # The document that posted this entry ("invoice" or "customer_payment"), if any.
    source_type: str | None
    source_id: int | None
    # None for an entry in the organisation's own currency.
    currency: str | None
    exchange_rate: RateOut | None
    created_at: datetime
    posted_at: datetime | None


class JournalEntryOut(JournalEntrySummaryOut):
    lines: list[JournalLineOut]


class JournalPageOut(BaseModel):
    items: list[JournalEntrySummaryOut]
    total: int


# --- Reports -------------------------------------------------------------------------


class TrialBalanceRowOut(BaseModel):
    account_id: int
    code: str
    name: str
    type: AccountType
    debit: MoneyOut
    credit: MoneyOut


class TrialBalanceOut(BaseModel):
    as_of: date
    rows: list[TrialBalanceRowOut]
    total_debit: MoneyOut
    total_credit: MoneyOut


class AccountTransactionOut(BaseModel):
    entry_id: int
    number: int
    entry_date: date
    description: str
    debit: MoneyOut
    credit: MoneyOut
    # Running balance, positive on the account's normal side.
    balance: MoneyOut


class AccountLedgerOut(BaseModel):
    account: AccountOut
    date_from: date | None
    date_to: date | None
    opening_balance: MoneyOut
    transactions: list[AccountTransactionOut]
    closing_balance: MoneyOut


class ReportLineOut(BaseModel):
    account_id: int
    code: str
    name: str
    # Positive on the normal side of the account's type.
    amount: MoneyOut


class ProfitAndLossOut(BaseModel):
    date_from: date
    date_to: date
    income: list[ReportLineOut]
    expenses: list[ReportLineOut]
    total_income: MoneyOut
    total_expenses: MoneyOut
    # Income less expenses; negative for a loss.
    net_profit: MoneyOut


class BalanceSheetOut(BaseModel):
    as_of: date
    assets: list[ReportLineOut]
    liabilities: list[ReportLineOut]
    equity: list[ReportLineOut]
    # Profit or loss of years that are not closed yet; it is part of equity.
    unclosed_earnings: MoneyOut
    total_assets: MoneyOut
    total_liabilities: MoneyOut
    total_equity: MoneyOut


# --- Opening balances ----------------------------------------------------------------


class OpeningBalancesIn(BaseModel):
    # The last day before the company starts keeping its books here.
    as_of: date
    lines: list[JournalLineIn] = Field(min_length=1, max_length=500)


class OpeningBalancesOut(BaseModel):
    # The entry that holds the opening balances, if they have been entered.
    entry_id: int | None
    entry_number: int | None
    as_of: date | None
