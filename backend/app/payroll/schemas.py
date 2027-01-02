from datetime import date, datetime
from decimal import Decimal
from typing import Annotated, Self

from pydantic import BaseModel, Field, StringConstraints, model_validator

from app.ledger.schemas import MoneyOut
from app.payroll.models import PayrollStatus

Amount = Annotated[Decimal, Field(ge=0, max_digits=19, decimal_places=4)]


class PayrollLineIn(BaseModel):
    employee_code: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=50)] | None
    ) = None
    employee_name: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
    ]
    gross: Amount
    deductions: Amount = Decimal(0)
    employer_cost: Amount = Decimal(0)

    @model_validator(mode="after")
    def _net_is_not_negative(self) -> Self:
        if self.deductions > self.gross:
            raise ValueError(f"{self.employee_name}: more is taken off than the gross pay")
        return self


class PayrollRunIn(BaseModel):
    period_start: date
    period_end: date
    pay_date: date
    # Where the figures come from, and the run's id there. A second request with the
    # same two returns the run already received.
    source: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30, to_lower=True)
    ] = "manual"
    external_id: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] | None = (
        None
    )
    notes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None
    lines: list[PayrollLineIn] = Field(min_length=1, max_length=5000)

    @model_validator(mode="after")
    def _period_in_order(self) -> Self:
        if self.period_end < self.period_start:
            raise ValueError("The period ends before it starts")
        return self


class PayrollPostIn(BaseModel):
    # Gross pay, and what the employer pays on top.
    salary_account_id: int
    employer_cost_account_id: int
    # What is owed to the tax office and others: deductions and employer costs.
    liability_account_id: int
    # Where net pay goes: the bank if it is paid now, or a liability if it is paid later.
    net_pay_account_id: int


class PayrollLineOut(BaseModel):
    id: int
    line_no: int
    employee_code: str | None
    employee_name: str
    gross: MoneyOut
    deductions: MoneyOut
    employer_cost: MoneyOut
    net: MoneyOut


class PayrollSummaryOut(BaseModel):
    id: int
    number: int | None
    status: PayrollStatus
    period_start: date
    period_end: date
    pay_date: date
    source: str
    external_id: str | None
    employees: int
    gross: MoneyOut
    deductions: MoneyOut
    employer_cost: MoneyOut
    net: MoneyOut


class PayrollRunOut(PayrollSummaryOut):
    notes: str | None
    journal_entry_id: int | None
    created_at: datetime
    posted_at: datetime | None
    voided_at: datetime | None
    lines: list[PayrollLineOut]


class VoidIn(BaseModel):
    entry_date: date
