"""Opening balances: what the accounts held on the day the company started here."""

from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ledger import journals
from app.ledger.common import Actor, audit
from app.ledger.models import Account, AccountType, EntryStatus, JournalEntry
from app.ledger.schemas import JournalEntryIn, JournalLineIn, OpeningBalancesIn

SOURCE = "opening_balance"
EQUITY_NAME = "Opening balance equity"


def balancing_account(session: Session) -> Account:
    """The equity account that takes the difference, made the first time it is needed."""
    account = session.scalar(
        select(Account).where(Account.name == EQUITY_NAME, Account.type == AccountType.EQUITY)
    )
    if account is not None:
        return account
    taken = set(session.scalars(select(Account.code)))
    code = next(str(number) for number in range(3900, 4000) if str(number) not in taken)
    account = Account(code=code, name=EQUITY_NAME, type=AccountType.EQUITY)
    session.add(account)
    session.flush()
    return account


def existing(session: Session) -> list[JournalEntry]:
    """Opening entries that are posted and not reversed."""
    reversed_ids = select(JournalEntry.reverses_id).where(JournalEntry.reverses_id.is_not(None))
    return list(
        session.scalars(
            select(JournalEntry)
            .where(
                JournalEntry.source_type == SOURCE,
                JournalEntry.status == EntryStatus.POSTED,
                JournalEntry.id.not_in(reversed_ids),
            )
            .order_by(JournalEntry.id)
        )
    )


def post_opening_balances(session: Session, actor: Actor, body: OpeningBalancesIn) -> JournalEntry:
    """Posts one entry with every balance given. What is missing to make it balance goes
    to "Opening balance equity", so a list taken from an old system need not be complete.
    """
    if existing(session):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Opening balances are already entered. Reverse that entry to enter them again.",
        )
    lines = [line for line in body.lines if line.debit or line.credit]
    if not lines:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Enter at least one balance")
    difference = sum((line.debit - line.credit for line in lines), Decimal(0))
    if difference:
        equity = balancing_account(session)
        if any(line.account_id == equity.id for line in lines):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"Leave {EQUITY_NAME} out: it takes whatever is needed to balance",
            )
        lines.append(
            JournalLineIn(
                account_id=equity.id,
                description="Balancing amount",
                debit=-difference if difference < 0 else Decimal(0),
                credit=difference if difference > 0 else Decimal(0),
            )
        )
    entry = journals.create_draft(
        session,
        actor,
        JournalEntryIn(entry_date=body.as_of, description="Opening balances", lines=lines),
    )
    entry.source_type = SOURCE
    journals.post_entry(session, actor, entry)
    audit(
        session,
        actor,
        "opening_balances.posted",
        "journal_entry",
        entry.id,
        {"as_of": str(body.as_of), "accounts": len(lines)},
    )
    return entry
