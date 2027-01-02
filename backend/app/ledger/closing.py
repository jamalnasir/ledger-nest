"""Year-end closing: moving a financial year's profit or loss to retained earnings."""

from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import utcnow_seconds
from app.ledger import journals
from app.ledger.accounts import has_children
from app.ledger.common import Actor, audit
from app.ledger.models import (
    Account,
    AccountType,
    FiscalYear,
    JournalEntry,
    JournalLine,
    Period,
    PeriodStatus,
)
from app.ledger.periods import closing_entry, find_period
from app.ledger.reports import net_by_account

ZERO = Decimal(0)


def _get_year(session: Session, year_id: int) -> FiscalYear:
    year = session.scalar(select(FiscalYear).where(FiscalYear.id == year_id).with_for_update())
    if year is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Financial year not found")
    return year


def _check_last_period_not_locked(session: Session, year: FiscalYear, doing: str) -> None:
    # The closing entry is dated on the last day of the year, so it goes into this period.
    period = find_period(session, year.end_date, lock=True)
    if period is not None and period.status is PeriodStatus.LOCKED:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"{period.name} is locked, so {year.name} cannot be {doing}",
        )


def close_fiscal_year(
    session: Session, actor: Actor, year_id: int, retained_earnings_account_id: int
) -> FiscalYear:
    """Closes a year.

    One entry, dated on the last day of the year, brings every income and expense account
    to zero and puts the difference (the profit or loss) into retained earnings. The
    year's open periods are then closed. A year with no income or expenses gets no entry.
    """
    year = _get_year(session, year_id)
    if year.closed_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"{year.name} is already closed")
    earlier = session.scalar(
        select(FiscalYear)
        .where(FiscalYear.end_date < year.start_date, FiscalYear.closed_at.is_(None))
        .order_by(FiscalYear.start_date)
        .limit(1)
    )
    if earlier is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Close {earlier.name} first")

    retained = session.scalar(select(Account).where(Account.id == retained_earnings_account_id))
    if retained is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Retained earnings account not found"
        )
    if (
        retained.type is not AccountType.EQUITY
        or not retained.is_active
        or has_children(session, retained.id)
    ):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Retained earnings must be an active equity account with no accounts under it",
        )
    _check_last_period_not_locked(session, year, "closed")

    # Every posted entry of the year counts, including an earlier closing entry and its
    # reversal, which cancel each other out.
    net = net_by_account(
        session, date_from=year.start_date, date_to=year.end_date, include_closing=True
    )
    accounts = session.scalars(
        select(Account)
        .where(Account.type.in_([AccountType.INCOME, AccountType.EXPENSE]))
        .order_by(Account.code)
    )
    lines: list[JournalLine] = []
    balance = ZERO  # debits less credits of all income and expense accounts: a loss if positive
    for account in accounts:
        amount = net.get(account.id, ZERO)
        if amount == 0:
            continue
        balance += amount
        # The opposite of what the account holds, which leaves it at zero.
        lines.append(
            JournalLine(
                account_id=account.id,
                debit=max(-amount, ZERO),
                credit=max(amount, ZERO),
            )
        )
    if balance != 0:
        lines.append(
            JournalLine(
                account_id=retained.id, debit=max(balance, ZERO), credit=max(-balance, ZERO)
            )
        )

    entry: JournalEntry | None = None
    if lines:
        for number, line in enumerate(lines, start=1):
            line.line_no = number
        entry = JournalEntry(
            entry_date=year.end_date,
            description=f"Year-end closing of {year.name}",
            closes_fiscal_year_id=year.id,
            created_by_id=actor.user_id,
            lines=lines,
        )
        session.add(entry)
        session.flush()
        journals.post_entry(session, actor, entry, closing=True)

    for period in session.scalars(
        select(Period).where(Period.fiscal_year_id == year.id, Period.status == PeriodStatus.OPEN)
    ):
        period.status = PeriodStatus.CLOSED
    year.closed_at = utcnow_seconds()
    audit(
        session,
        actor,
        "fiscal_year.closed",
        "fiscal_year",
        year.id,
        {
            "name": year.name,
            # Income less expenses; negative for a loss.
            "net_profit": f"{-balance:.4f}",
            "closing_entry_id": entry.id if entry else None,
        },
    )
    return year


def reopen_fiscal_year(session: Session, actor: Actor, year_id: int) -> FiscalYear:
    """Undoes a closing: the closing entry is reversed and the year is open again.

    The periods stay closed; reopen the ones that need more entries.
    """
    year = _get_year(session, year_id)
    if year.closed_at is None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"{year.name} is not closed")
    later = session.scalar(
        select(FiscalYear)
        .where(FiscalYear.start_date > year.end_date, FiscalYear.closed_at.is_not(None))
        .order_by(FiscalYear.start_date.desc())
        .limit(1)
    )
    if later is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Reopen {later.name} first")
    _check_last_period_not_locked(session, year, "reopened")

    entry = closing_entry(session, year.id)
    if entry is not None:
        journals.reverse_entry(
            session,
            actor,
            entry,
            year.end_date,
            f"Reopening of {year.name}: reversal of closing entry {entry.number}",
            closing=True,
        )
    year.closed_at = None
    audit(session, actor, "fiscal_year.reopened", "fiscal_year", year.id, {"name": year.name})
    return year
