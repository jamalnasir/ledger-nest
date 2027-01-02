from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.automation.models import RuleKind

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]


class ReminderConfig(BaseModel):
    kind: Literal["invoice_reminder"] = "invoice_reminder"
    # How many days after its due date an invoice is first reminded about.
    days_overdue: Annotated[int, Field(ge=0, le=365)] = 7
    # How many days to wait before reminding about the same invoice again.
    repeat_days: Annotated[int, Field(ge=1, le=365)] = 14
    # Added to the email, above the figures.
    message: Annotated[str, StringConstraints(strip_whitespace=True, max_length=1000)] | None = None


class RecurringConfig(BaseModel):
    kind: Literal["recurring_invoice"] = "recurring_invoice"
    # The invoice that is copied: its customer, lines and currency.
    source_invoice_id: int
    frequency: Literal["weekly", "monthly", "quarterly", "yearly"] = "monthly"
    # The date of the next copy.
    next_date: date
    # After this day no more copies are made.
    end_date: date | None = None
    # Post each copy, or leave it as a draft to check.
    post: bool = False


class RuleIn(BaseModel):
    name: Name
    is_active: bool = True
    config: Annotated[ReminderConfig | RecurringConfig, Field(discriminator="kind")]


class RuleOut(BaseModel):
    id: int
    name: str
    kind: RuleKind
    is_active: bool
    config: dict[str, object]
    last_run_at: datetime | None
    last_result: str | None


class RunOut(BaseModel):
    rule_id: int
    # What the run did, in a sentence.
    result: str
