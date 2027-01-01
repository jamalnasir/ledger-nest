"""Reports read straight from posted journal lines."""

from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ledger.accounts import to_account_out
from app.ledger.models import Account, EntryStatus, JournalEntry, JournalLine
from app.ledger.schemas import (
    AccountLedgerOut,
    AccountTransactionOut,
    TrialBalanceOut,
    TrialBalanceRowOut,
)

ZERO = Decimal(0)


def trial_balance(session: Session, as_of: date) -> TrialBalanceOut:
    """Each account's balance from all entries posted up to `as_of`.

    The balance is shown in the debit or the credit column, whichever side it falls on.
    The two columns always add up to the same amount.
    """
    sums = {
        account_id: (debit, credit)
        for account_id, debit, credit in session.execute(
            select(
                JournalLine.account_id, func.sum(JournalLine.debit), func.sum(JournalLine.credit)
            )
            .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
            .where(JournalEntry.status == EntryStatus.POSTED, JournalEntry.entry_date <= as_of)
            .group_by(JournalLine.account_id)
        )
    }
    rows: list[TrialBalanceRowOut] = []
    total_debit = total_credit = ZERO
    for account in session.scalars(select(Account).order_by(Account.code)):
        if account.id not in sums:
            continue
        debit, credit = sums[account.id]
        net = debit - credit
        row = TrialBalanceRowOut(
            account_id=account.id,
            code=account.code,
            name=account.name,
            type=account.type,
            debit=max(net, ZERO),
            credit=max(-net, ZERO),
        )
        rows.append(row)
        total_debit += row.debit
        total_credit += row.credit
    return TrialBalanceOut(
        as_of=as_of, rows=rows, total_debit=total_debit, total_credit=total_credit
    )


def account_ledger(
    session: Session, account: Account, date_from: date | None, date_to: date | None
) -> AccountLedgerOut:
    """The posted lines of one account with a running balance.

    Balances are positive on the account's normal side: debit for assets and expenses,
    credit for liabilities, equity and income.
    """
    sign = 1 if account.type.debit_normal else -1

    opening = ZERO
    if date_from is not None:
        debit, credit = session.execute(
            select(
                func.coalesce(func.sum(JournalLine.debit), 0),
                func.coalesce(func.sum(JournalLine.credit), 0),
            )
            .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
            .where(
                JournalLine.account_id == account.id,
                JournalEntry.status == EntryStatus.POSTED,
                JournalEntry.entry_date < date_from,
            )
        ).one()
        opening = sign * (Decimal(debit) - Decimal(credit))

    statement = (
        select(JournalLine, JournalEntry)
        .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
        .where(JournalLine.account_id == account.id, JournalEntry.status == EntryStatus.POSTED)
        .order_by(JournalEntry.entry_date, JournalEntry.number, JournalLine.line_no)
    )
    if date_from is not None:
        statement = statement.where(JournalEntry.entry_date >= date_from)
    if date_to is not None:
        statement = statement.where(JournalEntry.entry_date <= date_to)

    balance = opening
    transactions: list[AccountTransactionOut] = []
    for line, entry in session.execute(statement):
        balance += sign * (line.debit - line.credit)
        transactions.append(
            AccountTransactionOut(
                entry_id=entry.id,
                number=entry.number or 0,
                entry_date=entry.entry_date,
                description=line.description or entry.description,
                debit=line.debit,
                credit=line.credit,
                balance=balance,
            )
        )
    return AccountLedgerOut(
        account=to_account_out(account),
        date_from=date_from,
        date_to=date_to,
        opening_balance=opening,
        transactions=transactions,
        closing_balance=balance,
    )
