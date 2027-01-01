"""Bank accounts."""

from datetime import date
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.banking.models import BankAccount, Reconciliation, StatementLine
from app.banking.schemas import BankAccountIn, BankAccountOut
from app.ledger.accounts import has_children
from app.ledger.common import Actor, audit
from app.ledger.models import Account, AccountType, EntryStatus, JournalEntry, JournalLine

ZERO = Decimal(0)


def get_bank_account(session: Session, bank_account_id: int, *, lock: bool = False) -> BankAccount:
    statement = select(BankAccount).where(BankAccount.id == bank_account_id)
    if lock:
        statement = statement.with_for_update()
    bank_account = session.scalar(statement)
    if bank_account is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bank account not found")
    return bank_account


def ledger_balance(session: Session, account_id: int, as_of: date) -> Decimal:
    """The balance of a ledger account from posted entries: debits less credits."""
    debit, credit = session.execute(
        select(
            func.coalesce(func.sum(JournalLine.debit), 0),
            func.coalesce(func.sum(JournalLine.credit), 0),
        )
        .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
        .where(
            JournalLine.account_id == account_id,
            JournalEntry.status == EntryStatus.POSTED,
            JournalEntry.entry_date <= as_of,
        )
    ).one()
    return Decimal(debit) - Decimal(credit)


def reconciled_to(session: Session, bank_account_id: int) -> date | None:
    """The date of the latest finished reconciliation: lines up to it are locked."""
    return session.scalar(
        select(func.max(Reconciliation.statement_date)).where(
            Reconciliation.bank_account_id == bank_account_id
        )
    )


def to_bank_account_out(session: Session, bank_account: BankAccount) -> BankAccountOut:
    account = session.scalars(select(Account).where(Account.id == bank_account.account_id)).one()
    total, unmatched = session.execute(
        select(
            func.coalesce(func.sum(StatementLine.amount), 0),
            # Not FILTER (WHERE ...): MySQL does not have it.
            func.coalesce(func.sum(case((StatementLine.journal_line_id.is_(None), 1), else_=0)), 0),
        ).where(StatementLine.bank_account_id == bank_account.id)
    ).one()
    return BankAccountOut(
        id=bank_account.id,
        name=bank_account.name,
        account_id=account.id,
        account_code=account.code,
        account_name=account.name,
        bank_name=bank_account.bank_name,
        account_number=bank_account.account_number,
        is_active=bank_account.is_active,
        # Every posted entry, whatever its date: the figure must not depend on which day
        # it is where the server runs.
        ledger_balance=ledger_balance(session, account.id, date.max),
        statement_balance=Decimal(total),
        unmatched_lines=int(unmatched),
        reconciled_to=reconciled_to(session, bank_account.id),
    )


def list_bank_accounts(session: Session) -> list[BankAccountOut]:
    accounts = session.scalars(select(BankAccount).order_by(BankAccount.name)).all()
    return [to_bank_account_out(session, bank_account) for bank_account in accounts]


def bank_ledger_account_ids(session: Session) -> set[int]:
    """The ledger accounts that hold cash: every account linked to a bank account."""
    return set(session.scalars(select(BankAccount.account_id)))


def _check(session: Session, body: BankAccountIn, *, except_id: int | None = None) -> None:
    by_name = session.scalar(select(BankAccount.id).where(BankAccount.name == body.name))
    if by_name is not None and by_name != except_id:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"There is already a bank account named {body.name}"
        )
    account = session.scalar(select(Account).where(Account.id == body.account_id))
    if account is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Account not found")
    if account.type is not AccountType.ASSET:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "A bank account is held in an asset account of the ledger",
        )
    if has_children(session, account.id):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose an account with no accounts under it"
        )
    linked = session.scalar(select(BankAccount.id).where(BankAccount.account_id == account.id))
    if linked is not None and linked != except_id:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"{account.code} {account.name} already belongs to another bank account",
        )


def create_bank_account(session: Session, actor: Actor, body: BankAccountIn) -> BankAccount:
    _check(session, body)
    bank_account = BankAccount(
        name=body.name,
        account_id=body.account_id,
        bank_name=body.bank_name or None,
        account_number=body.account_number or None,
        is_active=body.is_active,
    )
    session.add(bank_account)
    session.flush()
    audit(
        session,
        actor,
        "bank_account.created",
        "bank_account",
        bank_account.id,
        {"name": bank_account.name, "account_id": bank_account.account_id},
    )
    return bank_account


def update_bank_account(
    session: Session, actor: Actor, bank_account: BankAccount, body: BankAccountIn
) -> BankAccount:
    _check(session, body, except_id=bank_account.id)
    if body.account_id != bank_account.account_id and _has_lines(session, bank_account.id):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This bank account has statement lines, so its ledger account cannot be changed",
        )
    before = {"name": bank_account.name, "is_active": bank_account.is_active}
    bank_account.name = body.name
    bank_account.account_id = body.account_id
    bank_account.bank_name = body.bank_name or None
    bank_account.account_number = body.account_number or None
    bank_account.is_active = body.is_active
    after = {"name": bank_account.name, "is_active": bank_account.is_active}
    changes = {
        field: {"from": before[field], "to": after[field]}
        for field in before
        if before[field] != after[field]
    }
    audit(session, actor, "bank_account.updated", "bank_account", bank_account.id, changes or None)
    return bank_account


def _has_lines(session: Session, bank_account_id: int) -> bool:
    found = session.scalar(
        select(StatementLine.id).where(StatementLine.bank_account_id == bank_account_id).limit(1)
    )
    return found is not None


def delete_bank_account(session: Session, actor: Actor, bank_account: BankAccount) -> None:
    """Only a bank account with no statement lines can be deleted."""
    if _has_lines(session, bank_account.id):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This bank account has statement lines. Make it inactive instead of deleting it.",
        )
    audit(
        session,
        actor,
        "bank_account.deleted",
        "bank_account",
        bank_account.id,
        {"name": bank_account.name},
    )
    session.delete(bank_account)
