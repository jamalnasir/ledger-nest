from datetime import date
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from app.items.models import ItemKind
from app.ledger.schemas import MoneyOut

Price = Annotated[Decimal, Field(ge=0, max_digits=19, decimal_places=4)]


class ItemIn(BaseModel):
    code: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=255)] | None = (
        None
    )
    kind: ItemKind = ItemKind.SERVICE
    unit: Annotated[str, StringConstraints(strip_whitespace=True, max_length=20)] | None = None
    sale_price: Price | None = None
    purchase_price: Price | None = None
    income_account_id: int | None = None
    expense_account_id: int | None = None
    sale_tax_rate_id: int | None = None
    purchase_tax_rate_id: int | None = None
    is_active: bool = True
    # Products only: keep count of the stock, and post its cost when it is sold.
    track_stock: bool = False
    reorder_level: Price | None = None


class ItemOut(BaseModel):
    id: int
    code: str
    name: str
    description: str | None
    kind: ItemKind
    unit: str | None
    sale_price: MoneyOut | None
    purchase_price: MoneyOut | None
    income_account_id: int | None
    expense_account_id: int | None
    sale_tax_rate_id: int | None
    purchase_tax_rate_id: int | None
    is_active: bool
    track_stock: bool = False
    reorder_level: MoneyOut | None = None
    # In all warehouses together. None for an item whose stock is not tracked.
    quantity_on_hand: MoneyOut | None = None


class ItemReportRowOut(BaseModel):
    # None: lines with no item.
    item_id: int | None
    code: str
    name: str
    quantity_sold: MoneyOut
    # Without tax. Credit notes count as negative.
    sales: MoneyOut
    quantity_bought: MoneyOut
    purchases: MoneyOut


class ItemReportOut(BaseModel):
    date_from: date
    date_to: date
    rows: list[ItemReportRowOut]
    total_sales: MoneyOut
    total_purchases: MoneyOut
