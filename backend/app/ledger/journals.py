"""Journal entries: drafts, posting and reversal."""

import hashlib
from datetime import date
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.approvals.service import check_approved
from app.core.db import utcnow_seconds
from app.ledger.accounts import has_children
from app.ledger.approvals import check_post_limit, check_second_person
from app.ledger.common import Actor, audit
from app.ledger.dimensions import check_tags
from app.ledger.documents import money_places, round_money
from app.ledger.models import (
    Account,
    DocumentSequence,
    EntryStatus,
    JournalEntry,
    JournalLine,
    PeriodStatus,
)
from app.ledger.periods import find_period
from app.ledger.schemas import (
    JournalEntryCreateIn,
    JournalEntryIn,
    JournalEntryOut,
    JournalEntrySummaryOut,
    JournalLineIn,
    JournalLineOut,
)
from app.tenancy.companies import company_currency

JOURNAL_SEQUENCE = "journal_entry"
# What `JournalEntry.source_type` can hold, with the words used for it in messages.
SOURCE_LABELS = {
    "invoice": "an invoice",
    "customer_payment": "a customer payment",
    "bill": "a bill",
    "vendor_payment": "a vendor payment",
    "expense": "an expense",
    "stock_adjustment": "a stock adjustment",
    "depreciation": "a depreciation run",
    "revaluation": "a currency revaluation",
    "loan": "a loan",
    "payroll": "a payroll run",
    "revenue_recognition": "a revenue schedule",
    "asset_disposal": "the disposal of an asset",
    "opening_balance": "the opening balances",
}


def next_number(session: Session, name: str) -> int:
    """Takes the next number of a sequence, keeping its row locked until the transaction ends."""
    locked = select(DocumentSequence).where(DocumentSequence.name == name).with_for_update()
    sequence = session.scalar(locked)
    if sequence is None:
        try:
            with session.begin_nested():
                session.add(DocumentSequence(name=name, next_number=1))
        except IntegrityError:
            pass  # another request created the row at the same moment
        sequence = session.scalars(locked).one()
    number = sequence.next_number
    sequence.next_number = number + 1
    return number


def request_hash(body: JournalEntryCreateIn) -> str:
    return hashlib.sha256(body.model_dump_json().encode()).hexdigest()


def get_entry(session: Session, entry_id: int, *, lock: bool = False) -> JournalEntry:
    statement = select(JournalEntry).where(JournalEntry.id == entry_id)
    if lock:
        statement = statement.with_for_update()
    entry = session.scalar(statement)
    if entry is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Journal entry not found")
    return entry


def find_by_idempotency_key(session: Session, key: str) -> JournalEntry | None:
    return session.scalar(select(JournalEntry).where(JournalEntry.idempotency_key == key))


def _check_accounts_exist(session: Session, lines: list[JournalLineIn]) -> None:
    wanted = {line.account_id for line in lines}
    found = set(session.scalars(select(Account.id).where(Account.id.in_(wanted))))
    if wanted - found:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "One of the lines uses an unknown account"
        )
    check_tags(session, {line.branch_id for line in lines}, {line.department_id for line in lines})


def _currency(session: Session, tenant_id: int, body: JournalEntryIn) -> tuple[str | None, int]:
    """The entry's foreign currency (None for the organisation's own) and the number of
    decimal places amounts in the organisation's currency are rounded to.
    """
    base = company_currency(session)
    if body.currency is None or body.currency == base:
        return None, money_places(base)
    if body.exchange_rate is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"Enter the exchange rate: what 1 {body.currency} is worth in {base}",
        )
    return body.currency, money_places(base)


def _build_lines(
    lines: list[JournalLineIn], rate: Decimal | None = None, places: int = 2
) -> list[JournalLine]:
    """The lines of an entry. With `rate`, the amounts given are in a foreign currency:
    they are kept as they are and also converted to the organisation's currency.
    """
    if rate is None:
        return [
            JournalLine(
                line_no=number,
                account_id=line.account_id,
                description=line.description or None,
                debit=line.debit,
                credit=line.credit,
                branch_id=line.branch_id,
                department_id=line.department_id,
            )
            for number, line in enumerate(lines, start=1)
        ]
    built = [
        JournalLine(
            line_no=number,
            account_id=line.account_id,
            description=line.description or None,
            debit=round_money(line.debit * rate, places),
            credit=round_money(line.credit * rate, places),
            foreign_debit=line.debit,
            foreign_credit=line.credit,
            branch_id=line.branch_id,
            department_id=line.department_id,
        )
        for number, line in enumerate(lines, start=1)
    ]
    if any(line.debit == 0 and line.credit == 0 for line in built):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "At this exchange rate one of the lines is worth nothing. Check the rate.",
        )
    # An entry that balances in its own currency must balance in the organisation's too.
    # Rounding each line can leave the two sides a fraction apart. The side with more
    # lines is where the rounding added up, so its largest line takes the difference.
    foreign_gap = sum((line.foreign_debit - line.foreign_credit for line in built), Decimal(0))
    gap = sum((line.debit - line.credit for line in built), Decimal(0))
    if foreign_gap == 0 and gap != 0:
        debits = [line for line in built if line.debit > 0]
        credits = [line for line in built if line.credit > 0]
        if len(credits) >= len(debits):
            max(credits, key=lambda line: line.credit).credit += gap
        else:
            max(debits, key=lambda line: line.debit).debit -= gap
    return built


def create_draft(
    session: Session,
    actor: Actor,
    body: JournalEntryIn,
    *,
    idempotency_key: str | None = None,
    idempotency_hash: str | None = None,
) -> JournalEntry:
    _check_accounts_exist(session, body.lines)
    currency, places = _currency(session, actor.tenant_id, body)
    rate = body.exchange_rate if currency else None
    entry = JournalEntry(
        entry_date=body.entry_date,
        description=body.description,
        reference=body.reference or None,
        currency=currency,
        exchange_rate=rate,
        created_by_id=actor.user_id,
        idempotency_key=idempotency_key,
        idempotency_hash=idempotency_hash,
        lines=_build_lines(body.lines, rate, places),
    )
    session.add(entry)
    session.flush()
    return entry


def _require_draft(entry: JournalEntry) -> None:
    if entry.status is not EntryStatus.DRAFT:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "A posted entry cannot be changed or deleted. Post a reversal instead.",
        )


def update_draft(session: Session, entry: JournalEntry, body: JournalEntryIn) -> JournalEntry:
    _require_draft(entry)
    _check_accounts_exist(session, body.lines)
    currency, places = _currency(session, entry.tenant_id, body)
    rate = body.exchange_rate if currency else None
    entry.entry_date = body.entry_date
    entry.description = body.description
    entry.reference = body.reference or None
    entry.currency = currency
    entry.exchange_rate = rate
    # Remove the old lines first, so the new ones can reuse their line numbers.
    entry.lines.clear()
    session.flush()
    entry.lines.extend(_build_lines(body.lines, rate, places))
    session.flush()
    return entry


def delete_draft(session: Session, entry: JournalEntry) -> None:
    _require_draft(entry)
    session.delete(entry)


def _totals(entry: JournalEntry) -> tuple[Decimal, Decimal]:
    debit = sum((line.debit for line in entry.lines), Decimal(0))
    credit = sum((line.credit for line in entry.lines), Decimal(0))
    return debit, credit


def post_entry(
    session: Session, actor: Actor, entry: JournalEntry, *, closing: bool = False
) -> JournalEntry:
    """Posts a draft: checks it, gives it the next number and makes it permanent.

    `closing` is for year-end closing entries only. They may use inactive accounts, which
    can still hold a balance, and go into a closed (but never a locked) period.
    """
    if entry.status is not EntryStatus.DRAFT:
        raise HTTPException(status.HTTP_409_CONFLICT, "This entry is already posted")

    if len(entry.lines) < 2:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "An entry needs at least two lines"
        )
    if entry.currency is not None:
        foreign_debit = sum((line.foreign_debit for line in entry.lines), Decimal(0))
        foreign_credit = sum((line.foreign_credit for line in entry.lines), Decimal(0))
        if foreign_debit != foreign_credit:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"The entry does not balance: debits are {entry.currency} {foreign_debit:.2f} "
                f"and credits are {entry.currency} {foreign_credit:.2f}",
            )
    debit, credit = _totals(entry)
    if debit != credit:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"The entry does not balance: debits are {debit:.2f} and credits are {credit:.2f}",
        )
    if not closing:
        check_post_limit(session, actor, debit)
        # Entries made by a document are checked there, against who prepared the
        # document; a reversal is one step and has no separate preparer.
        if entry.source_type is None and entry.reverses_id is None:
            check_second_person(session, actor, entry.created_by_id, "entry")
            check_approved(session, "journal_entry", entry.id, debit)

    account_ids = {line.account_id for line in entry.lines}
    checked: list[Account] = []
    if not closing:
        checked = list(session.scalars(select(Account).where(Account.id.in_(account_ids))))
    for account in checked:
        label = f"{account.code} {account.name}"
        if not account.is_active:
            raise HTTPException(status.HTTP_409_CONFLICT, f"Account {label} is inactive")
        if has_children(session, account.id):
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"Account {label} has accounts under it. Post to one of those instead.",
            )

    period = find_period(session, entry.entry_date, lock=True)
    if period is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"No financial period covers {entry.entry_date}. Add the financial year first.",
        )
    allowed = (PeriodStatus.OPEN, PeriodStatus.CLOSED) if closing else (PeriodStatus.OPEN,)
    if period.status not in allowed:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"The period {period.name} is {period.status.value}, so nothing can be posted to it",
        )

    entry.number = next_number(session, JOURNAL_SEQUENCE)
    entry.status = EntryStatus.POSTED
    entry.period_id = period.id
    entry.posted_by_id = actor.user_id
    entry.posted_at = utcnow_seconds()
    session.flush()
    audit(
        session,
        actor,
        "journal_entry.posted",
        "journal_entry",
        entry.id,
        {
            "number": entry.number,
            "entry_date": str(entry.entry_date),
            "total": f"{debit:.4f}",
            **({"reverses_id": entry.reverses_id} if entry.reverses_id else {}),
        },
    )
    return entry


def reversed_by(session: Session, entry_ids: list[int]) -> dict[int, int]:
    """Maps each reversed entry to the entry that reverses it."""
    if not entry_ids:
        return {}
    rows = session.execute(
        select(JournalEntry.reverses_id, JournalEntry.id).where(
            JournalEntry.reverses_id.in_(entry_ids)
        )
    )
    return {original: reversal for original, reversal in rows if original is not None}


def reverse_entry(
    session: Session,
    actor: Actor,
    entry: JournalEntry,
    on: date,
    description: str | None,
    *,
    closing: bool = False,
    document: bool = False,
) -> JournalEntry:
    """Posts a new entry that cancels `entry`: the same lines with debit and credit swapped.

    A year-end closing entry is reversed only by reopening its financial year, which
    calls this with `closing=True`. An entry posted by a document, such as an invoice, is
    reversed only by voiding that document, which calls this with `document=True`.
    """
    if entry.status is not EntryStatus.POSTED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only a posted entry can be reversed")
    if entry.closes_fiscal_year_id is not None and not closing:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This is a year-end closing entry. Reopen the financial year to undo it.",
        )
    # Opening balances are undone by reversing them; other documents are voided.
    if entry.source_type not in (None, "opening_balance") and not document:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"This entry was posted by {SOURCE_LABELS.get(entry.source_type, 'a document')}. "
            "Void that document to undo it.",
        )
    if entry.reverses_id is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This entry is itself a reversal. Post a new entry instead of reversing it.",
        )
    if reversed_by(session, [entry.id]):
        raise HTTPException(status.HTTP_409_CONFLICT, "This entry has already been reversed")

    reversal = JournalEntry(
        entry_date=on,
        description=description or f"Reversal of entry {entry.number}: {entry.description}"[:500],
        reference=entry.reference,
        reverses_id=entry.id,
        closes_fiscal_year_id=entry.closes_fiscal_year_id,
        source_type=None if entry.source_type == "opening_balance" else entry.source_type,
        source_id=entry.source_id,
        # A reversal cancels the original at the original's rate, whatever today's is.
        currency=entry.currency,
        exchange_rate=entry.exchange_rate,
        created_by_id=actor.user_id,
        lines=[
            JournalLine(
                line_no=line.line_no,
                account_id=line.account_id,
                description=line.description,
                debit=line.credit,
                credit=line.debit,
                foreign_debit=line.foreign_credit,
                foreign_credit=line.foreign_debit,
                branch_id=line.branch_id,
                department_id=line.department_id,
            )
            for line in entry.lines
        ],
    )
    session.add(reversal)
    session.flush()
    return post_entry(session, actor, reversal, closing=closing)


# --- Reading -------------------------------------------------------------------------


def _summary_fields(entry: JournalEntry, total: Decimal, reversal_id: int | None) -> dict:  # type: ignore[type-arg]
    return {
        "id": entry.id,
        "number": entry.number,
        "status": entry.status,
        "entry_date": entry.entry_date,
        "description": entry.description,
        "reference": entry.reference,
        "total": total,
        "reverses_id": entry.reverses_id,
        "reversed_by_id": reversal_id,
        "is_closing": entry.closes_fiscal_year_id is not None,
        "source_type": entry.source_type,
        "source_id": entry.source_id,
        "currency": entry.currency,
        "exchange_rate": entry.exchange_rate,
        "created_at": entry.created_at,
        "posted_at": entry.posted_at,
    }


def to_entry_out(session: Session, entry: JournalEntry) -> JournalEntryOut:
    accounts = {
        account.id: account
        for account in session.scalars(
            select(Account).where(Account.id.in_({line.account_id for line in entry.lines}))
        )
    }
    debit, _ = _totals(entry)
    return JournalEntryOut(
        **_summary_fields(entry, debit, reversed_by(session, [entry.id]).get(entry.id)),
        lines=[
            JournalLineOut(
                id=line.id,
                line_no=line.line_no,
                account_id=line.account_id,
                account_code=accounts[line.account_id].code,
                account_name=accounts[line.account_id].name,
                description=line.description,
                debit=line.debit,
                credit=line.credit,
                foreign_debit=line.foreign_debit,
                foreign_credit=line.foreign_credit,
                branch_id=line.branch_id,
                department_id=line.department_id,
            )
            for line in entry.lines
        ],
    )


def list_entries(
    session: Session, *, entry_status: EntryStatus | None, limit: int, offset: int
) -> tuple[list[JournalEntrySummaryOut], int]:
    """Entries newest first, with the number of entries that match in total."""
    filters = [] if entry_status is None else [JournalEntry.status == entry_status]
    total = session.scalar(select(func.count(JournalEntry.id)).where(*filters)) or 0
    entries = session.scalars(
        select(JournalEntry)
        .where(*filters)
        .order_by(JournalEntry.entry_date.desc(), JournalEntry.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    ids = [entry.id for entry in entries]
    totals: dict[int, Decimal] = {}
    if ids:
        totals = {
            entry_id: amount
            for entry_id, amount in session.execute(
                select(JournalLine.entry_id, func.sum(JournalLine.debit))
                .where(JournalLine.entry_id.in_(ids))
                .group_by(JournalLine.entry_id)
            )
        }
    reversals = reversed_by(session, ids)
    items = [
        JournalEntrySummaryOut(
            **_summary_fields(entry, totals.get(entry.id, Decimal(0)), reversals.get(entry.id))
        )
        for entry in entries
    ]
    return items, total
