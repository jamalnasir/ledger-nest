from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, model_validator

from app.inventory.models import CostingMethod, StockDocumentStatus
from app.ledger.schemas import MoneyOut

Code = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=20)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=255)]
PositiveQuantity = Annotated[Decimal, Field(gt=0, max_digits=19, decimal_places=4)]
SignedQuantity = Annotated[Decimal, Field(max_digits=19, decimal_places=4)]
Cost = Annotated[Decimal, Field(ge=0, max_digits=19, decimal_places=4)]


class InventorySettingsIn(BaseModel):
    costing_method: CostingMethod
    inventory_account_id: int
    cogs_account_id: int


class InventorySettingsOut(BaseModel):
    costing_method: CostingMethod
    # None: the default chart's account is gone and none has been chosen.
    inventory_account_id: int | None
    cogs_account_id: int | None
    # Stock has moved, so the method and the inventory account can no longer change.
    method_locked: bool


class WarehouseIn(BaseModel):
    code: Code
    name: Name
    address: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None
    is_default: bool = False
    is_active: bool = True


class WarehouseOut(BaseModel):
    id: int
    code: str
    name: str
    address: str | None
    is_default: bool
    is_active: bool


class StockWarehouseOut(BaseModel):
    warehouse_id: int
    quantity: MoneyOut
    value: MoneyOut


class StockRowOut(BaseModel):
    item_id: int
    code: str
    name: str
    unit: str | None
    quantity: MoneyOut
    value: MoneyOut
    # The value divided by the quantity; zero when there is none.
    average_cost: MoneyOut
    reorder_level: MoneyOut | None
    # At or below the reorder level.
    is_low: bool
    warehouses: list[StockWarehouseOut]


class StockOut(BaseModel):
    as_of: date
    rows: list[StockRowOut]
    total_value: MoneyOut
    # The balance of the inventory account on that day. It should equal the total value.
    ledger_value: MoneyOut | None


class MovementOut(BaseModel):
    id: int
    movement_date: date
    warehouse_id: int
    quantity: MoneyOut
    value: MoneyOut
    # What was in this warehouse (or all of them, when none was asked for) afterwards.
    balance_quantity: MoneyOut
    balance_value: MoneyOut
    source_type: str
    source_id: int
    description: str | None
    is_undo: bool


class MovementPageOut(BaseModel):
    items: list[MovementOut]
    total: int


class AdjustmentLineIn(BaseModel):
    item_id: int
    # Positive adds stock, negative takes it away.
    quantity: SignedQuantity
    # What one costs, for stock that is added. Left out: what the item costs now.
    unit_cost: Cost | None = None

    @model_validator(mode="after")
    def _moves_something(self) -> "AdjustmentLineIn":
        if self.quantity == 0:
            raise ValueError("The quantity cannot be zero")
        return self


class AdjustmentIn(BaseModel):
    adjustment_date: date
    warehouse_id: int
    account_id: int
    reason: Note | None = None
    lines: Annotated[list[AdjustmentLineIn], Field(min_length=1, max_length=200)]


class AdjustmentLineOut(BaseModel):
    id: int
    line_no: int
    item_id: int
    item_code: str
    item_name: str
    quantity: MoneyOut
    value: MoneyOut


class AdjustmentSummaryOut(BaseModel):
    id: int
    number: int
    status: StockDocumentStatus
    adjustment_date: date
    warehouse_id: int
    warehouse_name: str
    account_id: int
    reason: str | None
    # What was added less what was taken away.
    value: MoneyOut


class AdjustmentOut(AdjustmentSummaryOut):
    journal_entry_id: int | None
    created_at: datetime
    voided_at: datetime | None
    lines: list[AdjustmentLineOut]


class AdjustmentPageOut(BaseModel):
    items: list[AdjustmentSummaryOut]
    total: int


class TransferLineIn(BaseModel):
    item_id: int
    quantity: PositiveQuantity


class TransferIn(BaseModel):
    transfer_date: date
    from_warehouse_id: int
    to_warehouse_id: int
    notes: Note | None = None
    lines: Annotated[list[TransferLineIn], Field(min_length=1, max_length=200)]

    @model_validator(mode="after")
    def _goes_somewhere(self) -> "TransferIn":
        if self.from_warehouse_id == self.to_warehouse_id:
            raise ValueError("Choose two different warehouses")
        return self


class TransferLineOut(BaseModel):
    id: int
    line_no: int
    item_id: int
    item_code: str
    item_name: str
    quantity: MoneyOut
    value: MoneyOut


class TransferSummaryOut(BaseModel):
    id: int
    number: int
    status: StockDocumentStatus
    transfer_date: date
    from_warehouse_id: int
    from_warehouse_name: str
    to_warehouse_id: int
    to_warehouse_name: str
    notes: str | None
    value: MoneyOut


class TransferOut(TransferSummaryOut):
    created_at: datetime
    voided_at: datetime | None
    lines: list[TransferLineOut]


class TransferPageOut(BaseModel):
    items: list[TransferSummaryOut]
    total: int


class VoidStockDocumentIn(BaseModel):
    # The date stock moves back, and of the reversing journal entry if there is one.
    entry_date: date
