from datetime import date, datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, model_validator

from app.assets.models import AssetStatus, DepreciationMethod, RunStatus
from app.ledger.schemas import MoneyOut

Amount = Annotated[Decimal, Field(ge=0, max_digits=19, decimal_places=4)]


class AssetIn(BaseModel):
    code: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=50)]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = (
        None
    )
    acquired_on: date
    cost: Annotated[Decimal, Field(gt=0, max_digits=19, decimal_places=4)]
    salvage_value: Amount = Decimal(0)
    method: DepreciationMethod = DepreciationMethod.STRAIGHT_LINE
    useful_life_months: Annotated[int, Field(ge=1, le=1200)] | None = None
    annual_rate: Annotated[Decimal, Field(gt=0, le=100, max_digits=7, decimal_places=4)] | None = (
        None
    )
    # Left out: the day it was acquired.
    depreciation_start: date | None = None
    asset_account_id: int
    accumulated_account_id: int
    expense_account_id: int
    # For an asset brought in from an earlier system: what was already written off, and
    # the month end that was worked out to.
    opening_accumulated_depreciation: Amount = Decimal(0)
    depreciated_through: date | None = None

    @model_validator(mode="after")
    def _fits_together(self) -> "AssetIn":
        if self.salvage_value > self.cost:
            raise ValueError("The salvage value cannot be more than the cost")
        if self.method is DepreciationMethod.STRAIGHT_LINE and self.useful_life_months is None:
            raise ValueError("Enter the useful life in months")
        if self.method is DepreciationMethod.DECLINING_BALANCE and self.annual_rate is None:
            raise ValueError("Enter the yearly percentage")
        if self.opening_accumulated_depreciation > self.cost - self.salvage_value:
            raise ValueError("More was already written off than can be")
        if self.opening_accumulated_depreciation and self.depreciated_through is None:
            raise ValueError("Say up to which month end that depreciation was worked out")
        return self


class AssetOut(BaseModel):
    id: int
    code: str
    name: str
    description: str | None
    acquired_on: date
    cost: MoneyOut
    salvage_value: MoneyOut
    method: DepreciationMethod
    useful_life_months: int | None
    annual_rate: MoneyOut | None
    depreciation_start: date
    asset_account_id: int
    accumulated_account_id: int
    expense_account_id: int
    accumulated_depreciation: MoneyOut
    # The cost less what has been written off.
    book_value: MoneyOut
    depreciated_through: date | None
    status: AssetStatus
    disposed_on: date | None
    disposal_proceeds: MoneyOut | None
    disposal_entry_id: int | None
    # Depreciation has been posted, so the figures it was worked out from are fixed.
    is_locked: bool


class AssetHistoryOut(BaseModel):
    run_id: int
    number: int
    period_end: date
    amount: MoneyOut


class AssetDetailOut(AssetOut):
    history: list[AssetHistoryOut]


class RegisterOut(BaseModel):
    assets: list[AssetOut]
    total_cost: MoneyOut
    total_accumulated: MoneyOut
    total_book_value: MoneyOut


class RunIn(BaseModel):
    # The last day of the month to depreciate up to.
    period_end: date


class RunLineOut(BaseModel):
    asset_id: int
    code: str
    name: str
    amount: MoneyOut


class RunPreviewOut(BaseModel):
    period_end: date
    lines: list[RunLineOut]
    total: MoneyOut


class RunSummaryOut(BaseModel):
    id: int
    number: int
    status: RunStatus
    period_end: date
    total: MoneyOut
    journal_entry_id: int | None


class RunOut(RunSummaryOut):
    created_at: datetime
    voided_at: datetime | None
    lines: list[RunLineOut]


class VoidIn(BaseModel):
    entry_date: date


class DisposeIn(BaseModel):
    disposed_on: date
    # What it was sold for. Zero for something scrapped or lost.
    proceeds: Amount = Decimal(0)
    # Where the money went: a bank account, or receivables.
    proceeds_account_id: int | None = None
    # Where the gain or loss on the disposal goes.
    gain_loss_account_id: int | None = None
