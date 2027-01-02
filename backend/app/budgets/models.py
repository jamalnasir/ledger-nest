"""Budgets: what the company expects to earn and spend in each month of a year."""

from decimal import Decimal

from sqlalchemy import ForeignKeyConstraint, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.db import Base, BigId, IdMixin, Money, TimestampMixin
from app.tenancy.scoping import CompanyScoped, company_table_args


def _key(column: str, table: str, ondelete: str = "RESTRICT") -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["tenant_id", column], [f"{table}.tenant_id", f"{table}.id"], ondelete=ondelete
    )


class Budget(IdMixin, CompanyScoped, TimestampMixin, Base):
    """A plan for one financial year. A year can have several, such as a cautious one."""

    __tablename__ = "budgets"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "company_id", "fiscal_year_id", "name"),
        _key("fiscal_year_id", "fiscal_years", "CASCADE"),
    )

    name: Mapped[str] = mapped_column(String(100))
    fiscal_year_id: Mapped[int] = mapped_column(BigId)
    notes: Mapped[str | None] = mapped_column(String(500))

    lines: Mapped[list["BudgetLine"]] = relationship(
        primaryjoin="BudgetLine.budget_id == Budget.id",
        foreign_keys="BudgetLine.budget_id",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class BudgetLine(IdMixin, CompanyScoped, Base):
    """What one income or expense account is expected to come to in one period."""

    __tablename__ = "budget_lines"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "budget_id", "account_id", "period_id"),
        _key("budget_id", "budgets", "CASCADE"),
        _key("account_id", "accounts"),
        _key("period_id", "periods", "CASCADE"),
    )

    budget_id: Mapped[int] = mapped_column(BigId)
    account_id: Mapped[int] = mapped_column(BigId)
    period_id: Mapped[int] = mapped_column(BigId)
    # Income expected, or expense expected: a positive amount either way.
    amount: Mapped[Money] = mapped_column(default=Decimal(0))
