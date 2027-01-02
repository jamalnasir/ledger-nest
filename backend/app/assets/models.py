"""Fixed assets: things the company keeps and uses for years, and their depreciation.

The register does not record buying an asset: that is a bill, an expense or a journal
entry to the asset account. The register says how the cost is spread over the asset's
life, and posts that depreciation and, at the end, the disposal.
"""

import enum
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    ForeignKeyConstraint,
    Numeric,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import (
    Base,
    BigId,
    IdMixin,
    Money,
    TimestampMixin,
    UtcDateTime,
    str_enum,
    utcnow_seconds,
)
from app.tenancy.scoping import CompanyScoped, company_table_args


def _key(column: str, table: str, ondelete: str = "RESTRICT") -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["tenant_id", column], [f"{table}.tenant_id", f"{table}.id"], ondelete=ondelete
    )


class DepreciationMethod(enum.StrEnum):
    # The same amount every month over the useful life.
    STRAIGHT_LINE = "straight_line"
    # A percentage of what the asset is still worth, so more in the early years.
    DECLINING_BALANCE = "declining_balance"


class AssetStatus(enum.StrEnum):
    ACTIVE = "active"
    DISPOSED = "disposed"  # sold, scrapped or lost


class FixedAsset(IdMixin, CompanyScoped, TimestampMixin, Base):
    __tablename__ = "fixed_assets"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "company_id", "code"),
        _key("asset_account_id", "accounts"),
        _key("accumulated_account_id", "accounts"),
        _key("expense_account_id", "accounts"),
        _key("disposal_entry_id", "journal_entries"),
        CheckConstraint("cost > 0", name="cost_is_positive"),
        CheckConstraint("salvage_value >= 0 AND salvage_value <= cost", name="salvage_within_cost"),
    )

    code: Mapped[str] = mapped_column(String(50))
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str | None] = mapped_column(String(500))
    acquired_on: Mapped[date] = mapped_column(Date)
    cost: Mapped[Money]
    # What it is expected to fetch at the end of its life. This part is never depreciated.
    salvage_value: Mapped[Money] = mapped_column(default=Decimal(0))
    method: Mapped[DepreciationMethod] = mapped_column(
        str_enum(DepreciationMethod), default=DepreciationMethod.STRAIGHT_LINE
    )
    # Straight line: the months the cost is spread over.
    useful_life_months: Mapped[int | None]
    # Declining balance: the percentage of the remaining value written off each year.
    annual_rate: Mapped[Decimal | None] = mapped_column(Numeric(7, 4))
    # Depreciation starts with the month this day is in.
    depreciation_start: Mapped[date] = mapped_column(Date)
    # Where the cost sits, where depreciation gathers against it, and the expense.
    asset_account_id: Mapped[int] = mapped_column(BigId)
    accumulated_account_id: Mapped[int] = mapped_column(BigId)
    expense_account_id: Mapped[int] = mapped_column(BigId)
    # Depreciation so far, including any brought in from an earlier system.
    accumulated_depreciation: Mapped[Money] = mapped_column(default=Decimal(0))
    # The last month end depreciation was worked out for.
    depreciated_through: Mapped[date | None] = mapped_column(Date)
    status: Mapped[AssetStatus] = mapped_column(str_enum(AssetStatus), default=AssetStatus.ACTIVE)
    disposed_on: Mapped[date | None] = mapped_column(Date)
    disposal_proceeds: Mapped[Money | None]
    disposal_entry_id: Mapped[int | None] = mapped_column(BigId)


class RunStatus(enum.StrEnum):
    POSTED = "posted"
    VOID = "void"


class DepreciationRun(IdMixin, CompanyScoped, Base):
    """Depreciation of every asset up to a month end, posted as one journal entry."""

    __tablename__ = "depreciation_runs"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "company_id", "number"),
        _key("journal_entry_id", "journal_entries"),
    )

    number: Mapped[int] = mapped_column(BigId)
    status: Mapped[RunStatus] = mapped_column(str_enum(RunStatus), default=RunStatus.POSTED)
    period_end: Mapped[date] = mapped_column(Date)
    total: Mapped[Money]
    journal_entry_id: Mapped[int | None] = mapped_column(BigId)
    created_by_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow_seconds)
    voided_at: Mapped[datetime | None] = mapped_column(UtcDateTime)

    lines: Mapped[list["DepreciationLine"]] = relationship(
        primaryjoin="DepreciationLine.run_id == DepreciationRun.id",
        foreign_keys="DepreciationLine.run_id",
        order_by="DepreciationLine.id",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class DepreciationLine(IdMixin, CompanyScoped, Base):
    """What one run wrote off one asset."""

    __tablename__ = "depreciation_lines"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "run_id", "asset_id"),
        _key("run_id", "depreciation_runs", "CASCADE"),
        _key("asset_id", "fixed_assets"),
        CheckConstraint("amount > 0", name="amount_is_positive"),
    )

    run_id: Mapped[int] = mapped_column(BigId)
    asset_id: Mapped[int] = mapped_column(BigId)
    amount: Mapped[Money]
    # What the asset's `depreciated_through` was before, to put back if the run is voided.
    previous_through: Mapped[date | None] = mapped_column(Date)
