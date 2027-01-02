"""Products and services: what the company sells and buys, with the price, account and
tax each one usually goes with. Choosing one on a line fills the line in.

An item holds no stock itself. For a product whose stock is tracked, the quantities on
hand are kept by inventory, warehouse by warehouse.
"""

import enum
from decimal import Decimal

from sqlalchemy import ForeignKeyConstraint, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, BigId, IdMixin, TimestampMixin, str_enum
from app.tenancy.scoping import CompanyScoped, company_table_args


class ItemKind(enum.StrEnum):
    SERVICE = "service"
    PRODUCT = "product"


def _key(column: str, table: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["tenant_id", column], [f"{table}.tenant_id", f"{table}.id"], ondelete="RESTRICT"
    )


class Item(IdMixin, CompanyScoped, TimestampMixin, Base):
    __tablename__ = "items"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "company_id", "code"),
        _key("income_account_id", "accounts"),
        _key("expense_account_id", "accounts"),
        _key("sale_tax_rate_id", "tax_rates"),
        _key("purchase_tax_rate_id", "tax_rates"),
    )

    # The company's own code for it: a stock-keeping unit, a part number, a short name.
    code: Mapped[str] = mapped_column(String(50))
    name: Mapped[str] = mapped_column(String(200))
    # What is printed on the line. Empty: the name.
    description: Mapped[str | None] = mapped_column(String(255))
    kind: Mapped[ItemKind] = mapped_column(str_enum(ItemKind), default=ItemKind.SERVICE)
    # What one is: hour, day, piece, kg. Free text.
    unit: Mapped[str | None] = mapped_column(String(20))
    # Empty when the item is not sold, or not bought.
    sale_price: Mapped[Decimal | None] = mapped_column(Numeric(19, 4))
    purchase_price: Mapped[Decimal | None] = mapped_column(Numeric(19, 4))
    income_account_id: Mapped[int | None] = mapped_column(BigId)
    expense_account_id: Mapped[int | None] = mapped_column(BigId)
    sale_tax_rate_id: Mapped[int | None] = mapped_column(BigId)
    purchase_tax_rate_id: Mapped[int | None] = mapped_column(BigId)
    is_active: Mapped[bool] = mapped_column(default=True)
    # Products only: buying adds to stock and selling takes from it, at cost.
    track_stock: Mapped[bool] = mapped_column(default=False)
    # Stock at or below this is reported as low. Empty: never.
    reorder_level: Mapped[Decimal | None] = mapped_column(Numeric(19, 4))
