"""Banking tables: bank accounts, statement lines and finished reconciliations."""

from datetime import date, datetime

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import (
    Base,
    BigId,
    IdMixin,
    Money,
    TimestampMixin,
    UtcDateTime,
    utcnow_seconds,
)
from app.tenancy.scoping import CompanyScoped, company_table_args


def _bank_account_key() -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["tenant_id", "bank_account_id"],
        ["bank_accounts.tenant_id", "bank_accounts.id"],
        ondelete="RESTRICT",
    )


class BankAccount(IdMixin, CompanyScoped, TimestampMixin, Base):
    """A bank or cash account: one asset account of the ledger, with the bank's details."""

    __tablename__ = "bank_accounts"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "company_id", "name"),
        # One bank account per ledger account, so a statement explains exactly one balance.
        UniqueConstraint("tenant_id", "account_id"),
        ForeignKeyConstraint(
            ["tenant_id", "account_id"], ["accounts.tenant_id", "accounts.id"], ondelete="RESTRICT"
        ),
    )

    name: Mapped[str] = mapped_column(String(100))
    account_id: Mapped[int] = mapped_column(BigId)
    bank_name: Mapped[str | None] = mapped_column(String(100))
    # As printed on statements. Kept only to tell accounts apart.
    account_number: Mapped[str | None] = mapped_column(String(50))
    is_active: Mapped[bool] = mapped_column(default=True)


class StatementLine(IdMixin, CompanyScoped, Base):
    """One line of a bank statement. The amount is positive for money in, negative for out.

    A line is matched to at most one journal line on the bank account's ledger account,
    and a journal line to at most one statement line.
    """

    __tablename__ = "bank_statement_lines"
    __table_args__ = company_table_args(
        # The same line imported twice is stored once.
        UniqueConstraint("tenant_id", "bank_account_id", "fingerprint"),
        UniqueConstraint("tenant_id", "journal_line_id"),
        _bank_account_key(),
        ForeignKeyConstraint(
            ["tenant_id", "journal_line_id"],
            ["journal_lines.tenant_id", "journal_lines.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint("amount <> 0", name="amount_is_not_zero"),
        Index(
            "ix_bank_statement_lines_tenant_id_bank_account_id",
            "tenant_id",
            "bank_account_id",
            "line_date",
        ),
    )

    bank_account_id: Mapped[int] = mapped_column(BigId)
    line_date: Mapped[date] = mapped_column(Date)
    description: Mapped[str] = mapped_column(String(255))
    reference: Mapped[str | None] = mapped_column(String(100))
    amount: Mapped[Money]
    fingerprint: Mapped[str] = mapped_column(String(64))
    journal_line_id: Mapped[int | None] = mapped_column(BigId)
    matched_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow_seconds)


class Reconciliation(IdMixin, CompanyScoped, Base):
    """A finished reconciliation: on `statement_date` the statement and the books agreed.

    Statement lines dated on or before the latest reconciliation are locked.
    """

    __tablename__ = "bank_reconciliations"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "bank_account_id", "statement_date"),
        _bank_account_key(),
    )

    bank_account_id: Mapped[int] = mapped_column(BigId)
    statement_date: Mapped[date] = mapped_column(Date)
    statement_balance: Mapped[Money]
    # The ledger balance on the statement date, and the ledger items not yet on the
    # statement that explain the difference.
    ledger_balance: Mapped[Money]
    outstanding_total: Mapped[Money]
    finished_by_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("users.id"))
    finished_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow_seconds)
