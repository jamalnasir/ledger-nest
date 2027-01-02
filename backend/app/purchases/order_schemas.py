from datetime import date, datetime
from typing import Literal, Self

from pydantic import BaseModel, Field, model_validator

from app.ledger.schemas import MoneyOut
from app.purchases.schemas import BillLineIn, BillLineOut, Notes, Reference


class OrderIn(BaseModel):
    vendor_id: int
    order_date: date
    expected_date: date | None = None
    reference: Reference | None = None
    notes: Notes | None = None
    prices_include_tax: bool = False
    lines: list[BillLineIn] = Field(min_length=1, max_length=200)

    @model_validator(mode="after")
    def _expected_on_or_after_order_date(self) -> Self:
        if self.expected_date is not None and self.expected_date < self.order_date:
            raise ValueError("The expected date is before the order date")
        return self


class OrderSummaryOut(BaseModel):
    id: int
    number: int | None
    # "billed" once a bill has been made from the order.
    status: Literal["draft", "approved", "billed", "cancelled"]
    vendor_id: int
    vendor_name: str
    order_date: date
    expected_date: date | None
    reference: str | None
    prices_include_tax: bool
    subtotal: MoneyOut
    tax_total: MoneyOut
    total: MoneyOut
    bill_id: int | None


class OrderOut(OrderSummaryOut):
    notes: str | None
    created_at: datetime
    approved_at: datetime | None
    lines: list[BillLineOut]


class OrderPageOut(BaseModel):
    items: list[OrderSummaryOut]
    total: int
