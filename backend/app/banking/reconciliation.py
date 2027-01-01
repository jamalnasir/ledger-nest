"""Bank reconciliation: proving that the books explain the bank's balance on a date."""

from datetime import date
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, aliased

from app.banking.accounts import ledger_balance, reconciled_to
from app.banking.models import BankAccount, Reconciliation, StatementLine
from app.banking.schemas import (
    LedgerItemOut,
    ReconciliationIn,
    ReconciliationOut,
    ReconciliationReportOut,
)
from app.banking.statements import to_lines_out
from app.ledger.common import Actor, audit
from app.ledger.models import EntryStatus, JournalEntry, JournalLine

ZERO = Decimal(0)


def report(session: Session, bank_account: BankAccount, as_of: date) -> ReconciliationReportOut:
    """Compares the statement and the ledger on `as_of`.

    Two lists explain any difference between the two balances:

    * outstanding: in the books by `as_of` but on the statement later or not at all,
      such as a payment that has not cleared;
    * not in ledger: on the statement by `as_of` but in the books later or not at all.

    Statement balance + outstanding - not in ledger always equals the ledger balance.
    """
    lines = session.scalars(
        select(StatementLine)
        .where(StatementLine.bank_account_id == bank_account.id, StatementLine.line_date <= as_of)
        .order_by(StatementLine.line_date, StatementLine.id)
    ).all()
    statement_balance = sum((line.amount for line in lines), ZERO)

    # Ledger lines up to the date, each with the statement line it is matched to, if any.
    matched = aliased(StatementLine)
    ledger_rows = session.execute(
        select(JournalLine, JournalEntry, matched.line_date)
        .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
        .outerjoin(matched, matched.journal_line_id == JournalLine.id)
        .where(
            JournalLine.account_id == bank_account.account_id,
            JournalEntry.status == EntryStatus.POSTED,
            JournalEntry.entry_date <= as_of,
        )
        .order_by(JournalEntry.entry_date, JournalEntry.id)
    ).all()
    outstanding = [
        LedgerItemOut(
            journal_line_id=journal_line.id,
            entry_id=entry.id,
            entry_number=entry.number,
            entry_date=entry.entry_date,
            description=entry.description,
            amount=journal_line.debit - journal_line.credit,
        )
        for journal_line, entry, statement_date in ledger_rows
        if statement_date is None or statement_date > as_of
    ]
    in_ledger_by_date = {
        journal_line.id
        for journal_line, _entry, statement_date in ledger_rows
        if statement_date is not None
    }
    not_in_ledger = [line for line in lines if line.journal_line_id not in in_ledger_by_date]
    return ReconciliationReportOut(
        as_of=as_of,
        statement_balance=statement_balance,
        ledger_balance=ledger_balance(session, bank_account.account_id, as_of),
        outstanding=outstanding,
        outstanding_total=sum((item.amount for item in outstanding), ZERO),
        not_in_ledger=to_lines_out(session, not_in_ledger),
        not_in_ledger_total=sum((line.amount for line in not_in_ledger), ZERO),
        unmatched_count=sum(1 for line in lines if line.journal_line_id is None),
    )


def to_reconciliation_out(reconciliation: Reconciliation) -> ReconciliationOut:
    return ReconciliationOut(
        id=reconciliation.id,
        statement_date=reconciliation.statement_date,
        statement_balance=reconciliation.statement_balance,
        ledger_balance=reconciliation.ledger_balance,
        outstanding_total=reconciliation.outstanding_total,
        finished_at=reconciliation.finished_at,
    )


def list_reconciliations(session: Session, bank_account_id: int) -> list[Reconciliation]:
    return list(
        session.scalars(
            select(Reconciliation)
            .where(Reconciliation.bank_account_id == bank_account_id)
            .order_by(Reconciliation.statement_date.desc())
        )
    )


def finish(
    session: Session, actor: Actor, bank_account: BankAccount, body: ReconciliationIn
) -> Reconciliation:
    """Records that the statement and the books agree on a date, and locks the lines.

    It needs the statement lines up to the date to add up to the statement's closing
    balance, and every one of them to be matched to a ledger entry dated by then.
    """
    previous = reconciled_to(session, bank_account.id)
    if previous is not None and body.statement_date <= previous:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"This account is already reconciled to {previous}. Choose a later date.",
        )
    result = report(session, bank_account, body.statement_date)
    if result.statement_balance != body.statement_balance:
        difference = body.statement_balance - result.statement_balance
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"The statement lines up to {body.statement_date} add up to "
            f"{result.statement_balance:.2f}, not {body.statement_balance:.2f}. "
            f"Lines for {difference:.2f} are missing or wrong.",
        )
    if result.not_in_ledger:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"{len(result.not_in_ledger)} statement lines are not in the books by "
            f"{body.statement_date}. Match them or create entries for them first.",
        )
    reconciliation = Reconciliation(
        bank_account_id=bank_account.id,
        statement_date=body.statement_date,
        statement_balance=body.statement_balance,
        ledger_balance=result.ledger_balance,
        outstanding_total=result.outstanding_total,
        finished_by_id=actor.user_id,
    )
    session.add(reconciliation)
    session.flush()
    audit(
        session,
        actor,
        "bank_reconciliation.finished",
        "bank_account",
        bank_account.id,
        {
            "statement_date": str(body.statement_date),
            "statement_balance": f"{body.statement_balance:.4f}",
            "ledger_balance": f"{result.ledger_balance:.4f}",
        },
    )
    return reconciliation


def undo_latest(session: Session, actor: Actor, bank_account: BankAccount) -> None:
    """Removes the latest reconciliation, which unlocks its statement lines."""
    latest = session.scalar(
        select(Reconciliation)
        .where(Reconciliation.bank_account_id == bank_account.id)
        .order_by(Reconciliation.statement_date.desc())
        .limit(1)
    )
    if latest is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This account has no reconciliation to undo")
    audit(
        session,
        actor,
        "bank_reconciliation.undone",
        "bank_account",
        bank_account.id,
        {"statement_date": str(latest.statement_date)},
    )
    session.delete(latest)
