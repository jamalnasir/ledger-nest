from datetime import date
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from app.insights.models import ScheduleStatus
from app.ledger.models import AccountType
from app.ledger.schemas import MoneyOut

# --- Consolidation -------------------------------------------------------------------


class ConsolidationCompanyOut(BaseModel):
    id: int
    name: str
    currency: str
    # What one unit of its currency is worth in the reporting currency.
    rate: MoneyOut
    # Income less expenses between the two dates, in the reporting currency.
    profit: MoneyOut


class ConsolidationRowOut(BaseModel):
    code: str
    name: str
    type: AccountType
    # One amount for each company, in the order of `companies`, then all together.
    amounts: list[MoneyOut]
    total: MoneyOut
    # An account between companies of the group: shown, but left out of every total.
    eliminated: bool = False


class ConsolidationOut(BaseModel):
    date_from: date
    date_to: date
    currency: str
    companies: list[ConsolidationCompanyOut]
    # Balances on `date_to`, each the way it is usually read: assets and expenses as
    # debits, liabilities, equity and income as credits.
    rows: list[ConsolidationRowOut]
    totals: dict[str, MoneyOut]
    profit: MoneyOut
    # What the accounts between companies fail to cancel by. Zero when each company's
    # record of what it owes and sold agrees with the other's.
    elimination_difference: MoneyOut = Decimal(0)


# --- Revenue recognition -------------------------------------------------------------


class ScheduleIn(BaseModel):
    invoice_id: int
    # The income account the invoice credited, and the liability that holds it meanwhile.
    income_account_id: int
    deferred_account_id: int
    # In the company's currency. Not more than the invoice's income on that account.
    amount: Annotated[Decimal, Field(gt=0, max_digits=19, decimal_places=4)]
    start_date: date
    months: Annotated[int, Field(ge=1, le=240)]
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=255)] | None = (
        None
    )


class ScheduleOut(BaseModel):
    id: int
    invoice_id: int
    invoice_number: str
    customer_name: str
    description: str
    amount: MoneyOut
    income_account_id: int
    deferred_account_id: int
    start_date: date
    months: int
    status: ScheduleStatus
    recognised: MoneyOut
    # Still held back as a liability.
    deferred: MoneyOut
    recognised_through: date | None


class RecogniseIn(BaseModel):
    # The last day of the month to recognise income up to.
    period_end: date


class RecogniseOut(BaseModel):
    period_end: date
    schedules: int
    amount: MoneyOut


class CancelIn(BaseModel):
    entry_date: date


# --- Cash forecast and late payers ---------------------------------------------------


class ForecastWeekOut(BaseModel):
    week_start: date
    inflow: MoneyOut
    outflow: MoneyOut
    # Cash expected at the end of the week.
    balance: MoneyOut


class ForecastOut(BaseModel):
    as_of: date
    opening_cash: MoneyOut
    weeks: list[ForecastWeekOut]
    lowest_balance: MoneyOut
    lowest_week: date
    # What it is built from, so it can be judged.
    receivables: MoneyOut
    payables: MoneyOut
    loan_payments: MoneyOut


class LatePayerOut(BaseModel):
    customer_id: int
    customer_name: str
    # Days after the due date that money arrived, on average, weighted by amount.
    average_days_late: int
    payments_counted: int
    open: MoneyOut
    overdue: MoneyOut
    # on_time, late or very_late.
    rating: str


# --- Unusual entries -----------------------------------------------------------------


class AnomalyOut(BaseModel):
    # weekend, round_amount, backdated, large, duplicate_bill or control_account.
    kind: str
    # What was noticed, in a sentence.
    detail: str
    entry_id: int | None
    entry_number: int | None
    entry_date: date
    amount: MoneyOut
    # The document behind the entry, if one made it.
    source_type: str | None
    source_id: int | None


# --- Accountant workspace ------------------------------------------------------------


class ClientOut(BaseModel):
    organisation_id: int
    organisation_name: str
    role: str
    companies: int
    currency: str
    cash: MoneyOut
    receivables_overdue: MoneyOut
    payables_overdue: MoneyOut
    # Things waiting for someone: drafts, unmatched bank lines, approvals.
    drafts: int
    unmatched_bank_lines: int
    pending_approvals: int
    last_entry_date: date | None
