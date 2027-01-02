from datetime import date
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, Field

from app.currency.models import RevaluationStatus
from app.ledger.schemas import MoneyOut, RateOut

Rate = Annotated[Decimal, Field(gt=0, max_digits=18, decimal_places=8)]


class ExposureOut(BaseModel):
    currency: str
    # What customers owe and what is owed to vendors in this currency, credit taken off.
    receivable: MoneyOut
    payable: MoneyOut
    # The two together as they stand in the books, in the company's currency.
    booked: MoneyOut
    # The rate last used on a document or a revaluation in this currency.
    last_rate: RateOut | None


class RateLookupOut(BaseModel):
    currency: str
    rate: RateOut | None


class RevaluationIn(BaseModel):
    as_of: date
    # What one unit of each currency is worth in the company's currency on that day.
    rates: dict[str, Rate] = Field(min_length=1)


class RevaluationOut(BaseModel):
    id: int
    number: int
    status: RevaluationStatus
    as_of: date
    rates: dict[str, str]
    result: MoneyOut
    journal_entry_id: int | None
    reversal_entry_id: int | None


class VoidIn(BaseModel):
    entry_date: date
