"""Entries worth a second look. These are rules, not a judgement: each says what it saw."""

import statistics
from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.insights.schemas import AnomalyOut
from app.inventory.stock import find_accounts
from app.ledger.models import Account, EntryStatus, JournalEntry, JournalLine
from app.purchases.bills import bill_label
from app.purchases.models import Bill, BillKind, BillStatus, Vendor
from app.purchases.settings import find_payable_account
from app.sales.settings import find_receivable_account

ZERO = Decimal(0)
ROUND = Decimal(1000)
# An account needs this many lines in the past year before "unusually large" means anything.
MIN_LINES = 10


def find_anomalies(session: Session, today: date, days: int = 90) -> list[AnomalyOut]:
    since = today - timedelta(days=days)
    found: list[AnomalyOut] = []

    def flag(kind: str, detail: str, entry: JournalEntry, amount: Decimal) -> None:
        found.append(
            AnomalyOut(
                kind=kind,
                detail=detail,
                entry_id=entry.id,
                entry_number=entry.number,
                entry_date=entry.entry_date,
                amount=amount,
                source_type=entry.source_type,
                source_id=entry.source_id,
            )
        )

    accounts = {account.id: account for account in session.scalars(select(Account))}
    receivable, payable = find_receivable_account(session), find_payable_account(session)
    _, inventory, _ = find_accounts(session)
    control = {account.id for account in (receivable, payable, inventory) if account is not None}

    # What each account usually sees, from a year of posted lines.
    year = session.execute(
        select(JournalLine.account_id, JournalLine.debit, JournalLine.credit)
        .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
        .where(
            JournalEntry.status == EntryStatus.POSTED,
            JournalEntry.entry_date >= today - timedelta(days=365),
        )
    )
    sizes: dict[int, list[float]] = {}
    for account_id, debit, credit in year:
        sizes.setdefault(account_id, []).append(float(debit + credit))
    limits = {
        account_id: statistics.fmean(values) + 3 * statistics.pstdev(values)
        for account_id, values in sizes.items()
        if len(values) >= MIN_LINES and statistics.pstdev(values) > 0
    }

    entries = session.scalars(
        select(JournalEntry)
        .where(
            JournalEntry.status == EntryStatus.POSTED,
            JournalEntry.entry_date >= since,
            JournalEntry.reverses_id.is_(None),
        )
        .order_by(JournalEntry.entry_date.desc(), JournalEntry.id.desc())
        .limit(2000)
    )
    for entry in entries:
        total = sum((line.debit for line in entry.lines), ZERO)
        manual = entry.source_type is None
        if manual and entry.entry_date.weekday() >= 5:
            flag("weekend", f"A manual entry dated a {entry.entry_date:%A}.", entry, total)
        if manual and total >= ROUND and total % ROUND == 0:
            flag("round_amount", "A manual entry for a round amount.", entry, total)
        if entry.posted_at is not None and (entry.posted_at.date() - entry.entry_date).days > 30:
            late = (entry.posted_at.date() - entry.entry_date).days
            flag("backdated", f"Posted {late} days after the date it carries.", entry, total)
        if manual:
            touched = sorted(
                f"{accounts[line.account_id].code} {accounts[line.account_id].name}"
                for line in entry.lines
                if line.account_id in control and line.account_id in accounts
            )
            if touched:
                flag(
                    "control_account",
                    f"A manual entry to {', '.join(dict.fromkeys(touched))}, which documents "
                    "normally post to.",
                    entry,
                    total,
                )
        for line in entry.lines:
            size = line.debit + line.credit
            limit = limits.get(line.account_id)
            if limit is not None and float(size) > limit and line.account_id in accounts:
                account = accounts[line.account_id]
                flag(
                    "large",
                    f"{size:,.2f} on {account.code} {account.name} is far above what that "
                    "account usually sees.",
                    entry,
                    size,
                )

    # The same vendor billing the same amount twice within a week.
    recent = list(
        session.scalars(
            select(Bill)
            .where(
                Bill.kind == BillKind.BILL,
                Bill.status == BillStatus.POSTED,
                Bill.bill_date >= since,
            )
            .order_by(Bill.vendor_id, Bill.total, Bill.bill_date)
        )
    )
    names = dict(session.execute(select(Vendor.id, Vendor.name)).all())
    for earlier, later in zip(recent, recent[1:], strict=False):
        if (
            earlier.vendor_id == later.vendor_id
            and earlier.total == later.total
            and (later.bill_date - earlier.bill_date).days <= 7
        ):
            found.append(
                AnomalyOut(
                    kind="duplicate_bill",
                    detail=f"{names.get(later.vendor_id, 'A vendor')} billed {later.total:,.2f} "
                    f"twice within a week: {bill_label(earlier)} and {bill_label(later)}.",
                    entry_id=later.journal_entry_id,
                    entry_number=None,
                    entry_date=later.bill_date,
                    amount=later.base_total,
                    source_type="bill",
                    source_id=later.id,
                )
            )
    found.sort(key=lambda row: (row.entry_date, row.entry_id or 0), reverse=True)
    return found
