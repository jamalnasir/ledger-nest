from datetime import date
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from app.ledger.schemas import MoneyOut
from app.projects.models import ProjectStatus

Amount = Annotated[Decimal, Field(ge=0, max_digits=19, decimal_places=4)]
Hours = Annotated[Decimal, Field(gt=0, le=1000, max_digits=9, decimal_places=2)]


class ProjectIn(BaseModel):
    code: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    customer_id: int | None = None
    status: ProjectStatus = ProjectStatus.ACTIVE
    hourly_rate: Amount | None = None
    budget: Amount | None = None
    notes: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None = None


class ProjectOut(BaseModel):
    id: int
    code: str
    name: str
    customer_id: int | None
    customer_name: str | None
    status: ProjectStatus
    hourly_rate: MoneyOut | None
    budget: MoneyOut | None
    notes: str | None
    # From posted documents that name the project, without tax, in the company's currency.
    income: MoneyOut
    costs: MoneyOut
    profit: MoneyOut
    hours: MoneyOut
    # Billable time not yet on an invoice, and what it comes to.
    unbilled_hours: MoneyOut
    unbilled_amount: MoneyOut


class TimeEntryIn(BaseModel):
    entry_date: date
    person: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    hours: Hours
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=255)] | None = (
        None
    )
    billable: bool = True
    # Left out: the project's hourly rate.
    rate: Amount | None = None


class TimeEntryOut(BaseModel):
    id: int
    project_id: int
    entry_date: date
    person: str
    hours: MoneyOut
    description: str | None
    billable: bool
    rate: MoneyOut
    amount: MoneyOut
    # The invoice it is on, if it has been billed.
    invoice_id: int | None


class InvoiceTimeIn(BaseModel):
    invoice_date: date
    # The income account of the lines.
    account_id: int
    # Only time up to this day. Left out: all of it.
    up_to: date | None = None
