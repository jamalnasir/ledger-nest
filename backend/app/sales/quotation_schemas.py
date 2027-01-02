from datetime import date, datetime
from typing import Literal, Self

from pydantic import BaseModel, Field, model_validator

from app.ledger.schemas import MoneyOut
from app.sales.schemas import InvoiceLineIn, InvoiceLineOut, Notes, Reference


class QuotationIn(BaseModel):
    customer_id: int
    quotation_date: date
    # The last day the prices hold. Left out: no end date.
    valid_until: date | None = None
    reference: Reference | None = None
    notes: Notes | None = None
    prices_include_tax: bool = False
    lines: list[InvoiceLineIn] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def _valid_until_on_or_after_date(self) -> Self:
        if self.valid_until is not None and self.valid_until < self.quotation_date:
            raise ValueError("The quotation would end before its own date")
        return self


class QuotationSummaryOut(BaseModel):
    id: int
    number: int | None
    # "invoiced" once an invoice has been made from the quotation; "expired" when it was
    # sent and its last day has passed without an answer.
    status: Literal["draft", "sent", "accepted", "declined", "invoiced", "expired"]
    customer_id: int
    customer_name: str
    quotation_date: date
    valid_until: date | None
    reference: str | None
    prices_include_tax: bool
    subtotal: MoneyOut
    tax_total: MoneyOut
    total: MoneyOut
    invoice_id: int | None


class QuotationOut(QuotationSummaryOut):
    notes: str | None
    created_at: datetime
    sent_at: datetime | None
    lines: list[InvoiceLineOut]


class QuotationPageOut(BaseModel):
    items: list[QuotationSummaryOut]
    total: int
