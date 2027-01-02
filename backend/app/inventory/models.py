"""Inventory tables: warehouses, what is in them, and every movement of stock.

Stock is kept perpetually: each receipt, sale, adjustment and transfer writes a
movement with a quantity and a value, and the value is posted to the ledger at the same
moment. So the stock on hand, the movements and the inventory account always agree.
"""

import enum
from datetime import date, datetime
from decimal import Decimal

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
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

Quantity = Numeric(19, 4)


def _key(column: str, table: str, ondelete: str = "RESTRICT") -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["tenant_id", column], [f"{table}.tenant_id", f"{table}.id"], ondelete=ondelete
    )


class CostingMethod(enum.StrEnum):
    # Every unit on hand costs the same: the value on hand divided by the quantity.
    AVERAGE = "average"
    # First in, first out: what leaves takes the cost of the oldest receipt still there.
    FIFO = "fifo"


class Warehouse(IdMixin, CompanyScoped, TimestampMixin, Base):
    """A place stock is kept: a warehouse, a shop, a van."""

    __tablename__ = "warehouses"
    __table_args__ = company_table_args(UniqueConstraint("tenant_id", "company_id", "code"))

    code: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(200))
    address: Mapped[str | None] = mapped_column(String(500))
    # The one used when a line names no warehouse.
    is_default: Mapped[bool] = mapped_column(default=False)
    is_active: Mapped[bool] = mapped_column(default=True)


class InventorySettings(IdMixin, CompanyScoped, TimestampMixin, Base):
    """One row per company: how stock is costed, and the accounts it is posted to."""

    __tablename__ = "inventory_settings"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "company_id"),
        _key("inventory_account_id", "accounts"),
        _key("cogs_account_id", "accounts"),
    )

    costing_method: Mapped[CostingMethod] = mapped_column(
        str_enum(CostingMethod), default=CostingMethod.AVERAGE
    )
    # The asset account that holds the value of stock. Empty: account 1200 of the default chart.
    inventory_account_id: Mapped[int | None] = mapped_column(BigId)
    # The expense account the cost of what is sold goes to. Empty: account 5000.
    cogs_account_id: Mapped[int | None] = mapped_column(BigId)


class StockLevel(IdMixin, CompanyScoped, Base):
    """What there is of one item in one warehouse: the sum of its movements."""

    __tablename__ = "stock_levels"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "item_id", "warehouse_id"),
        _key("item_id", "items"),
        _key("warehouse_id", "warehouses"),
        CheckConstraint("quantity >= 0", name="quantity_is_not_negative"),
    )

    item_id: Mapped[int] = mapped_column(BigId)
    warehouse_id: Mapped[int] = mapped_column(BigId)
    quantity: Mapped[Decimal] = mapped_column(Quantity, default=Decimal(0))
    value: Mapped[Money] = mapped_column(default=Decimal(0))


class StockMovement(IdMixin, CompanyScoped, Base):
    """Stock coming into a warehouse (positive) or leaving it (negative).

    Movements are never changed or deleted. One is undone by another that is its
    opposite and points back at it.
    """

    __tablename__ = "stock_movements"
    __table_args__ = company_table_args(
        _key("item_id", "items"),
        _key("warehouse_id", "warehouses"),
        CheckConstraint("quantity <> 0", name="quantity_is_not_zero"),
        Index("ix_stock_movements_tenant_id_item_id", "tenant_id", "item_id", "warehouse_id", "id"),
        Index("ix_stock_movements_tenant_id_source", "tenant_id", "source_type", "source_id"),
    )

    item_id: Mapped[int] = mapped_column(BigId)
    warehouse_id: Mapped[int] = mapped_column(BigId)
    movement_date: Mapped[date] = mapped_column(Date)
    quantity: Mapped[Decimal] = mapped_column(Quantity)
    # What the quantity is worth, with the same sign. This is what the ledger was posted with.
    value: Mapped[Money]
    # First in, first out only: how much of a receipt is still there, and its worth.
    remaining_quantity: Mapped[Decimal] = mapped_column(Quantity, default=Decimal(0))
    remaining_value: Mapped[Money] = mapped_column(default=Decimal(0))
    # The document that moved the stock: invoice, bill, stock_adjustment, stock_transfer.
    source_type: Mapped[str] = mapped_column(String(30))
    source_id: Mapped[int] = mapped_column(BigId)
    description: Mapped[str | None] = mapped_column(String(255))
    # The movement this one undoes.
    reverses_id: Mapped[int | None] = mapped_column(BigId)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow_seconds)


class StockDocumentStatus(enum.StrEnum):
    POSTED = "posted"
    VOID = "void"


class StockAdjustment(IdMixin, CompanyScoped, Base):
    """A correction of stock: opening stock, a count, damage, loss.

    It takes effect as it is recorded. What is added is debited to inventory and credited
    to the account chosen; what is taken away goes the other way.
    """

    __tablename__ = "stock_adjustments"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "company_id", "number"),
        _key("warehouse_id", "warehouses"),
        _key("account_id", "accounts"),
        _key("journal_entry_id", "journal_entries"),
    )

    number: Mapped[int] = mapped_column(BigId)
    status: Mapped[StockDocumentStatus] = mapped_column(
        str_enum(StockDocumentStatus), default=StockDocumentStatus.POSTED
    )
    adjustment_date: Mapped[date] = mapped_column(Date)
    warehouse_id: Mapped[int] = mapped_column(BigId)
    # The other side of the entry: an expense for a loss, equity for opening stock.
    account_id: Mapped[int] = mapped_column(BigId)
    reason: Mapped[str | None] = mapped_column(String(255))
    # Empty when what was adjusted is worth nothing.
    journal_entry_id: Mapped[int | None] = mapped_column(BigId)
    created_by_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow_seconds)
    voided_at: Mapped[datetime | None] = mapped_column(UtcDateTime)

    lines: Mapped[list["StockAdjustmentLine"]] = relationship(
        primaryjoin="StockAdjustmentLine.adjustment_id == StockAdjustment.id",
        foreign_keys="StockAdjustmentLine.adjustment_id",
        order_by="StockAdjustmentLine.line_no",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class StockAdjustmentLine(IdMixin, CompanyScoped, Base):
    __tablename__ = "stock_adjustment_lines"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "adjustment_id", "line_no"),
        _key("adjustment_id", "stock_adjustments", "CASCADE"),
        _key("item_id", "items"),
    )

    adjustment_id: Mapped[int] = mapped_column(BigId)
    line_no: Mapped[int]
    item_id: Mapped[int] = mapped_column(BigId)
    # Positive adds stock, negative takes it away.
    quantity: Mapped[Decimal] = mapped_column(Quantity)
    # What was added or taken away is worth, with the same sign as the quantity.
    value: Mapped[Money] = mapped_column(default=Decimal(0))


class StockTransfer(IdMixin, CompanyScoped, Base):
    """Stock moved from one warehouse to another, at what it cost.

    Nothing is posted to the ledger: the company owns the same stock as before.
    """

    __tablename__ = "stock_transfers"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "company_id", "number"),
        _key("from_warehouse_id", "warehouses"),
        _key("to_warehouse_id", "warehouses"),
        CheckConstraint("from_warehouse_id <> to_warehouse_id", name="warehouses_differ"),
    )

    number: Mapped[int] = mapped_column(BigId)
    status: Mapped[StockDocumentStatus] = mapped_column(
        str_enum(StockDocumentStatus), default=StockDocumentStatus.POSTED
    )
    transfer_date: Mapped[date] = mapped_column(Date)
    from_warehouse_id: Mapped[int] = mapped_column(BigId)
    to_warehouse_id: Mapped[int] = mapped_column(BigId)
    notes: Mapped[str | None] = mapped_column(String(255))
    created_by_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow_seconds)
    voided_at: Mapped[datetime | None] = mapped_column(UtcDateTime)

    lines: Mapped[list["StockTransferLine"]] = relationship(
        primaryjoin="StockTransferLine.transfer_id == StockTransfer.id",
        foreign_keys="StockTransferLine.transfer_id",
        order_by="StockTransferLine.line_no",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class StockTransferLine(IdMixin, CompanyScoped, Base):
    __tablename__ = "stock_transfer_lines"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "transfer_id", "line_no"),
        _key("transfer_id", "stock_transfers", "CASCADE"),
        _key("item_id", "items"),
        CheckConstraint("quantity > 0", name="quantity_is_positive"),
    )

    transfer_id: Mapped[int] = mapped_column(BigId)
    line_no: Mapped[int]
    item_id: Mapped[int] = mapped_column(BigId)
    quantity: Mapped[Decimal] = mapped_column(Quantity)
    # What was moved is worth: its cost where it came from.
    value: Mapped[Money] = mapped_column(default=Decimal(0))
