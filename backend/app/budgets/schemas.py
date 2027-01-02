from datetime import date
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from app.ledger.models import AccountType
from app.ledger.schemas import MoneyOut

Amount = Annotated[Decimal, Field(ge=0, max_digits=19, decimal_places=4)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
Notes = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]


class BudgetLineIn(BaseModel):
    account_id: int
    # One amount for each period of the year, in order.
    amounts: list[Amount] = Field(min_length=1, max_length=24)


class BudgetCreateIn(BaseModel):
    name: Name
    fiscal_year_id: int
    notes: Notes | None = None


class BudgetIn(BaseModel):
    name: Name
    notes: Notes | None = None
    lines: list[BudgetLineIn] = Field(max_length=500)


class BudgetSummaryOut(BaseModel):
    id: int
    name: str
    fiscal_year_id: int
    fiscal_year_name: str
    notes: str | None
    total_income: MoneyOut
    total_expenses: MoneyOut


class BudgetPeriodOut(BaseModel):
    id: int
    name: str
    start_date: date
    end_date: date


class BudgetLineOut(BaseModel):
    account_id: int
    amounts: list[MoneyOut]


class BudgetOut(BudgetSummaryOut):
    periods: list[BudgetPeriodOut]
    lines: list[BudgetLineOut]


class BudgetReportRowOut(BaseModel):
    account_id: int
    code: str
    name: str
    type: AccountType
    budget: MoneyOut
    actual: MoneyOut
    # Actual less budget: more income than planned is positive, and so is more spending.
    difference: MoneyOut


class BudgetReportOut(BaseModel):
    budget_id: int
    budget_name: str
    date_from: date
    date_to: date
    rows: list[BudgetReportRowOut]
    income_budget: MoneyOut
    income_actual: MoneyOut
    expense_budget: MoneyOut
    expense_actual: MoneyOut
    # Income less expenses.
    profit_budget: MoneyOut
    profit_actual: MoneyOut
