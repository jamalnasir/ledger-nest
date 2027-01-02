"""General ledger tables: accounts, financial years, periods and journal entries.

Every table belongs to one company of a tenant, and every link is a composite foreign
key on (tenant_id, id), so a row can never point at another organisation's data.
"""

import enum
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    Date,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Numeric,
    String,
    UniqueConstraint,
    event,
    inspect,
)
from sqlalchemy.orm import Mapped, ORMExecuteState, Session, mapped_column, relationship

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


class AccountType(enum.StrEnum):
    ASSET = "asset"
    LIABILITY = "liability"
    EQUITY = "equity"
    INCOME = "income"
    EXPENSE = "expense"

    @property
    def debit_normal(self) -> bool:
        """Assets and expenses grow with debits; the other types grow with credits."""
        return self in (AccountType.ASSET, AccountType.EXPENSE)


class CashFlowSection(enum.StrEnum):
    """Where a change in an account's balance goes on the cash flow statement."""

    OPERATING = "operating"  # day-to-day trading: receivables, payables, tax
    INVESTING = "investing"  # buying and selling things kept for years, such as equipment
    FINANCING = "financing"  # money from and to owners and lenders


class Account(IdMixin, CompanyScoped, TimestampMixin, Base):
    """One account in a tenant's chart of accounts.

    The parent link is a composite foreign key on (tenant_id, parent_id), so an account
    can never be placed under another tenant's account.
    """

    __tablename__ = "accounts"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "company_id", "code"),
        ForeignKeyConstraint(
            ["tenant_id", "parent_id"],
            ["accounts.tenant_id", "accounts.id"],
            ondelete="RESTRICT",
        ),
    )

    code: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(200))
    type: Mapped[AccountType] = mapped_column(str_enum(AccountType))
    parent_id: Mapped[int | None] = mapped_column(BigId)
    is_active: Mapped[bool] = mapped_column(default=True)
    # Empty: operating for assets and liabilities, financing for equity.
    cash_flow: Mapped[CashFlowSection | None] = mapped_column(str_enum(CashFlowSection))
    # Holds what is owed between companies of the same organisation, or sales and
    # purchases between them. Left out when the companies are added together.
    is_intercompany: Mapped[bool] = mapped_column(default=False)


class Branch(IdMixin, CompanyScoped, TimestampMixin, Base):
    """A place the company trades from. Entries can be tagged with one, for reports."""

    __tablename__ = "branches"
    __table_args__ = company_table_args(UniqueConstraint("tenant_id", "company_id", "code"))

    code: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(100))
    is_active: Mapped[bool] = mapped_column(default=True)


class Department(IdMixin, CompanyScoped, TimestampMixin, Base):
    """A part of the company that costs and income are followed for: a cost centre."""

    __tablename__ = "departments"
    __table_args__ = company_table_args(UniqueConstraint("tenant_id", "company_id", "code"))

    code: Mapped[str] = mapped_column(String(20))
    name: Mapped[str] = mapped_column(String(100))
    is_active: Mapped[bool] = mapped_column(default=True)


class FiscalYear(IdMixin, CompanyScoped, TimestampMixin, Base):
    """A financial year of twelve monthly periods."""

    __tablename__ = "fiscal_years"
    __table_args__ = company_table_args(UniqueConstraint("tenant_id", "company_id", "start_date"))

    name: Mapped[str] = mapped_column(String(50))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    # Set when the year is closed: its profit or loss has been moved to retained earnings.
    closed_at: Mapped[datetime | None] = mapped_column(UtcDateTime)


class PeriodStatus(enum.StrEnum):
    OPEN = "open"  # entries can be posted
    CLOSED = "closed"  # no posting; an admin can reopen it
    LOCKED = "locked"  # no posting, for good


class Period(IdMixin, CompanyScoped, TimestampMixin, Base):
    """One month of a financial year. Entries can only be posted into an open period."""

    __tablename__ = "periods"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "company_id", "start_date"),
        ForeignKeyConstraint(
            ["tenant_id", "fiscal_year_id"],
            ["fiscal_years.tenant_id", "fiscal_years.id"],
            ondelete="CASCADE",
        ),
    )

    fiscal_year_id: Mapped[int] = mapped_column(BigId)
    name: Mapped[str] = mapped_column(String(50))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    status: Mapped[PeriodStatus] = mapped_column(str_enum(PeriodStatus), default=PeriodStatus.OPEN)


class EntryStatus(enum.StrEnum):
    DRAFT = "draft"
    POSTED = "posted"


class JournalEntry(IdMixin, CompanyScoped, Base):
    """A journal entry: a set of debit and credit lines that add up to the same amount.

    A draft can be edited and deleted. Once posted, the entry and its lines can never be
    changed or deleted; a mistake is corrected by posting a reversal, which is a new entry
    whose `reverses_id` points at the original.
    """

    __tablename__ = "journal_entries"
    __table_args__ = company_table_args(
        # Posted entries are numbered 1, 2, 3... per organisation, with no gaps.
        UniqueConstraint("tenant_id", "company_id", "number"),
        UniqueConstraint("tenant_id", "company_id", "idempotency_key"),
        # An entry can be reversed only once.
        UniqueConstraint("tenant_id", "reverses_id"),
        ForeignKeyConstraint(
            ["tenant_id", "period_id"], ["periods.tenant_id", "periods.id"], ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "reverses_id"],
            ["journal_entries.tenant_id", "journal_entries.id"],
            ondelete="RESTRICT",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "closes_fiscal_year_id"],
            ["fiscal_years.tenant_id", "fiscal_years.id"],
            ondelete="RESTRICT",
        ),
        Index("ix_journal_entries_tenant_id_entry_date", "tenant_id", "entry_date", "id"),
    )

    number: Mapped[int | None] = mapped_column(BigId)
    status: Mapped[EntryStatus] = mapped_column(str_enum(EntryStatus), default=EntryStatus.DRAFT)
    entry_date: Mapped[date] = mapped_column(Date)
    description: Mapped[str] = mapped_column(String(500))
    reference: Mapped[str | None] = mapped_column(String(100))
    period_id: Mapped[int | None] = mapped_column(BigId)
    reverses_id: Mapped[int | None] = mapped_column(BigId)
    # Set on a year-end closing entry and on the entry that undoes one. These move profit
    # to retained earnings, so the profit and loss report leaves them out.
    closes_fiscal_year_id: Mapped[int | None] = mapped_column(BigId)
    # Set on an entry that a document posted, such as an invoice, and on the entry that
    # undoes it. Such an entry is reversed by voiding its document, not by hand.
    source_type: Mapped[str | None] = mapped_column(String(30))
    source_id: Mapped[int | None] = mapped_column(BigId)
    # Set on an entry made in another currency than the organisation's own: the currency,
    # and how many units of the organisation's currency one unit of it was worth.
    currency: Mapped[str | None] = mapped_column(String(3))
    exchange_rate: Mapped[Decimal | None] = mapped_column(Numeric(18, 8))
    # A client-chosen key: sending the same request twice creates one entry, not two.
    idempotency_key: Mapped[str | None] = mapped_column(String(100))
    idempotency_hash: Mapped[str | None] = mapped_column(String(64))
    created_by_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("users.id"))
    posted_by_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow_seconds)
    posted_at: Mapped[datetime | None] = mapped_column(UtcDateTime)

    lines: Mapped[list["JournalLine"]] = relationship(
        primaryjoin="JournalLine.entry_id == JournalEntry.id",
        foreign_keys="JournalLine.entry_id",
        back_populates="entry",
        order_by="JournalLine.line_no",
        cascade="all, delete-orphan",
        passive_deletes=True,
    )


class JournalLine(IdMixin, CompanyScoped, Base):
    """One debit or credit to one account. Exactly one of the two amounts is above zero."""

    __tablename__ = "journal_lines"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "entry_id", "line_no"),
        ForeignKeyConstraint(
            ["tenant_id", "entry_id"],
            ["journal_entries.tenant_id", "journal_entries.id"],
            ondelete="CASCADE",
        ),
        ForeignKeyConstraint(
            ["tenant_id", "account_id"], ["accounts.tenant_id", "accounts.id"], ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "branch_id"], ["branches.tenant_id", "branches.id"], ondelete="RESTRICT"
        ),
        ForeignKeyConstraint(
            ["tenant_id", "department_id"],
            ["departments.tenant_id", "departments.id"],
            ondelete="RESTRICT",
        ),
        CheckConstraint(
            "(debit > 0 AND credit = 0) OR (debit = 0 AND credit > 0)", name="one_sided"
        ),
        Index("ix_journal_lines_tenant_id_account_id", "tenant_id", "account_id"),
    )

    entry_id: Mapped[int] = mapped_column(BigId)
    line_no: Mapped[int]
    account_id: Mapped[int] = mapped_column(BigId)
    description: Mapped[str | None] = mapped_column(String(255))
    debit: Mapped[Money] = mapped_column(default=Decimal(0))
    credit: Mapped[Money] = mapped_column(default=Decimal(0))
    # The amounts in the entry's own currency, when that is not the organisation's.
    # `debit` and `credit` always hold the organisation's currency, which reports add up.
    foreign_debit: Mapped[Money] = mapped_column(default=Decimal(0))
    foreign_credit: Mapped[Money] = mapped_column(default=Decimal(0))
    # Optional tags, for reports by branch and by department.
    branch_id: Mapped[int | None] = mapped_column(BigId)
    department_id: Mapped[int | None] = mapped_column(BigId)

    entry: Mapped[JournalEntry] = relationship(
        primaryjoin="JournalLine.entry_id == JournalEntry.id",
        foreign_keys=entry_id,
        back_populates="lines",
    )


class DocumentSequence(IdMixin, CompanyScoped, Base):
    """The next number for one kind of document in one organisation.

    The row is locked while a number is taken and the number is used in the same
    transaction, so numbers have no gaps: a failed posting gives its number back.
    """

    __tablename__ = "document_sequences"
    __table_args__ = company_table_args(UniqueConstraint("tenant_id", "company_id", "name"))

    name: Mapped[str] = mapped_column(String(50))
    next_number: Mapped[int] = mapped_column(BigId, default=1)


# --- Posted entries cannot be changed ------------------------------------------------


class PostedEntryImmutableError(RuntimeError):
    """Raised when code tries to change or delete a posted journal entry or its lines."""


_IMMUTABLE_MESSAGE = "Posted journal entries cannot be changed or deleted. Post a reversal."


def _was_posted(entry: JournalEntry) -> bool:
    """Whether the entry is posted in the database, ignoring changes not yet flushed."""
    state = inspect(entry)
    if not state.persistent:
        return False
    history = state.attrs.status.history
    before = history.deleted[0] if history.deleted else entry.status
    return before is EntryStatus.POSTED


def _entry_of(session: Session, line: JournalLine) -> JournalEntry | None:
    # A line taken out of `entry.lines` no longer has `line.entry`, but keeps its entry_id.
    if line.entry is not None:
        return line.entry
    return None if line.entry_id is None else session.get(JournalEntry, line.entry_id)


@event.listens_for(Session, "before_flush")
def _refuse_changes_to_posted_entries(
    session: Session, _flush_context: Any, _instances: Any
) -> None:
    for obj in (*session.new, *session.dirty, *session.deleted):
        if isinstance(obj, JournalEntry):
            changed = obj in session.deleted or (obj in session.dirty and session.is_modified(obj))
            if changed and _was_posted(obj):
                raise PostedEntryImmutableError(_IMMUTABLE_MESSAGE)
        elif isinstance(obj, JournalLine):
            changed = obj not in session.dirty or session.is_modified(obj)
            entry = _entry_of(session, obj)
            if changed and entry is not None and _was_posted(entry):
                raise PostedEntryImmutableError(_IMMUTABLE_MESSAGE)


@event.listens_for(Session, "do_orm_execute")
def _refuse_bulk_changes_to_entries(state: ORMExecuteState) -> None:
    # Bulk UPDATE and DELETE skip the flush check above, so they are not allowed at all.
    if (state.is_update or state.is_delete) and any(
        mapper.class_ in (JournalEntry, JournalLine) for mapper in state.all_mappers
    ):
        raise PostedEntryImmutableError(
            "Journal entries cannot be changed with bulk UPDATE or DELETE statements."
        )
