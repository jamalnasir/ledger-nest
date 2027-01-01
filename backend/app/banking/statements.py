"""Bank statement lines: import, matching to the ledger, and entries made from a line."""

import csv
import hashlib
import io
import re
from datetime import date, datetime
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.banking.accounts import reconciled_to
from app.banking.models import BankAccount, StatementLine
from app.banking.schemas import (
    DateFormat,
    LedgerItemOut,
    MatchedEntryOut,
    StatementImportOut,
    StatementLineIn,
    StatementLineOut,
)
from app.core.db import utcnow_seconds
from app.ledger import journals
from app.ledger.common import Actor, audit
from app.ledger.models import EntryStatus, JournalEntry, JournalLine
from app.ledger.schemas import JournalEntryIn, JournalLineIn

MAX_IMPORT_LINES = 5000

# Header names banks use, lower case. The first one found in the file is used.
_DATE = ("date", "transaction date", "posting date", "posted date", "value date")
_DESCRIPTION = ("description", "details", "narrative", "memo", "payee", "name", "transaction")
_REFERENCE = ("reference", "ref", "cheque number", "check number", "transaction id")
_AMOUNT = ("amount",)
_MONEY_IN = ("money in", "paid in", "credit", "credits", "deposit", "deposits")
_MONEY_OUT = ("money out", "paid out", "debit", "debits", "withdrawal", "withdrawals")
_DATE_PATTERNS = {"iso": "%Y/%m/%d", "dmy": "%d/%m/%Y", "mdy": "%m/%d/%Y"}


def _fingerprint(
    on: date, amount: Decimal, description: str, reference: str | None, nth: int
) -> str:
    """Identifies a statement line, so importing a file twice adds nothing the second time.

    `nth` tells apart lines that are alike in every other way, such as two card payments
    of the same amount at the same shop on one day.
    """
    text = f"{on}|{amount:.4f}|{description.strip().lower()}|{(reference or '').strip().lower()}"
    return hashlib.sha256(f"{text}|{nth}".encode()).hexdigest()


def invalid(message: str) -> HTTPException:
    return HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, message)


def _parse_amount(text: str) -> Decimal:
    """Reads "1,234.50", "(45.00)", "-45.00" and "$12". An empty cell is zero."""
    cleaned = re.sub(r"[^\d.,()\-+]", "", text)
    if cleaned == "":
        return Decimal(0)
    negative = cleaned.startswith("(") or cleaned.endswith("-") or cleaned.startswith("-")
    digits = re.sub(r"[(),\-+]", "", cleaned)
    amount = Decimal(digits)
    return -amount if negative else amount


def _parse_date(text: str, date_format: DateFormat) -> date:
    normalised = re.sub(r"[-.]", "/", text.strip())
    return datetime.strptime(normalised, _DATE_PATTERNS[date_format]).date()  # noqa: DTZ007


def parse_csv(csv_text: str, date_format: DateFormat) -> list[StatementLineIn]:
    """Reads a bank's CSV export.

    The file needs a header row with a date, a description, and either one amount column
    (negative for money out) or separate columns for money in and money out.
    """
    reader = csv.reader(io.StringIO(csv_text.lstrip("\ufeff")))
    rows = [row for row in reader if any(cell.strip() for cell in row)]
    if len(rows) < 2:
        raise invalid("The file has no lines. It needs a header row and at least one line.")
    if len(rows) - 1 > MAX_IMPORT_LINES:
        raise invalid(f"The file has more than {MAX_IMPORT_LINES} lines. Import it in parts.")
    header = [cell.strip().lower() for cell in rows[0]]

    def column(names: tuple[str, ...]) -> int | None:
        return next((header.index(name) for name in names if name in header), None)

    date_at, description_at = column(_DATE), column(_DESCRIPTION)
    amount_at, in_at, out_at = column(_AMOUNT), column(_MONEY_IN), column(_MONEY_OUT)
    reference_at = column(_REFERENCE)
    if date_at is None or description_at is None:
        raise invalid('The file needs columns named "Date" and "Description"')
    if amount_at is None and (in_at is None or out_at is None):
        raise invalid('The file needs an "Amount" column, or "Money in" and "Money out" columns')

    def cell(row: list[str], index: int | None) -> str:
        return row[index].strip() if index is not None and index < len(row) else ""

    lines = []
    for number, row in enumerate(rows[1:], start=2):
        try:
            on = _parse_date(cell(row, date_at), date_format)
        except ValueError:
            raise invalid(
                f'Row {number}: "{cell(row, date_at)}" is not a date in the chosen format'
            ) from None
        try:
            if amount_at is not None:
                amount = _parse_amount(cell(row, amount_at))
            else:
                amount = abs(_parse_amount(cell(row, in_at))) - abs(
                    _parse_amount(cell(row, out_at))
                )
        except InvalidOperation:
            raise invalid(f"Row {number}: the amount is not a number") from None
        if amount == 0:
            continue  # banks add lines such as "balance brought forward" with no amount
        if amount != round(amount, 4) or abs(amount) >= Decimal(10) ** 15:
            raise invalid(f"Row {number}: the amount has too many digits")
        lines.append(
            StatementLineIn(
                line_date=on,
                description=(cell(row, description_at) or "(no description)")[:255],
                reference=cell(row, reference_at)[:100] or None,
                amount=amount,
            )
        )
    return lines


def add_lines(
    session: Session,
    actor: Actor,
    bank_account: BankAccount,
    lines: list[StatementLineIn],
    *,
    skip_duplicates: bool,
) -> StatementImportOut:
    """Adds statement lines. An import skips lines already there; a line typed by hand
    is always added, because the user has said it is a separate line.
    """
    locked_to = reconciled_to(session, bank_account.id)
    existing = set(
        session.scalars(
            select(StatementLine.fingerprint).where(
                StatementLine.bank_account_id == bank_account.id
            )
        )
    )
    seen: dict[str, int] = {}
    imported = duplicates = locked = 0
    for line in lines:
        key = _fingerprint(line.line_date, line.amount, line.description, line.reference, 0)
        nth = seen.get(key, 0)
        seen[key] = nth + 1
        fingerprint = _fingerprint(
            line.line_date, line.amount, line.description, line.reference, nth
        )
        if not skip_duplicates:
            while fingerprint in existing:
                nth += 1
                fingerprint = _fingerprint(
                    line.line_date, line.amount, line.description, line.reference, nth
                )
        elif fingerprint in existing:
            duplicates += 1
            continue
        if locked_to is not None and line.line_date <= locked_to:
            locked += 1
            continue
        existing.add(fingerprint)
        session.add(
            StatementLine(
                bank_account_id=bank_account.id,
                line_date=line.line_date,
                description=line.description,
                reference=line.reference or None,
                amount=line.amount,
                fingerprint=fingerprint,
            )
        )
        imported += 1
    session.flush()
    if imported:
        audit(
            session,
            actor,
            "bank_statement.lines_added",
            "bank_account",
            bank_account.id,
            {"lines": imported, "duplicates": duplicates},
        )
    return StatementImportOut(imported=imported, duplicates=duplicates, locked=locked)


def get_line(session: Session, line_id: int, *, lock: bool = False) -> StatementLine:
    statement = select(StatementLine).where(StatementLine.id == line_id)
    if lock:
        statement = statement.with_for_update()
    line = session.scalar(statement)
    if line is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Statement line not found")
    return line


def _require_unlocked(session: Session, line: StatementLine) -> None:
    locked_to = reconciled_to(session, line.bank_account_id)
    if locked_to is not None and line.line_date <= locked_to:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"This line is part of the reconciliation to {locked_to} and cannot be changed",
        )


def delete_line(session: Session, line: StatementLine) -> None:
    _require_unlocked(session, line)
    if line.journal_line_id is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Unmatch this line before deleting it")
    session.delete(line)


# --- Matching ------------------------------------------------------------------------


def _signed(line: JournalLine) -> Decimal:
    """A journal line on a bank account as the bank sees it: a debit is money in."""
    return line.debit - line.credit


def candidates(session: Session, line: StatementLine, *, limit: int = 20) -> list[LedgerItemOut]:
    """Posted ledger lines on the bank's account, for the same amount, not yet matched.

    The closest in date come first.
    """
    bank_account = session.scalars(
        select(BankAccount).where(BankAccount.id == line.bank_account_id)
    ).one()
    rows = session.execute(
        select(JournalLine, JournalEntry)
        .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
        .outerjoin(StatementLine, StatementLine.journal_line_id == JournalLine.id)
        .where(
            JournalLine.account_id == bank_account.account_id,
            JournalEntry.status == EntryStatus.POSTED,
            StatementLine.id.is_(None),
            (JournalLine.debit - JournalLine.credit) == line.amount,
        )
    ).all()
    nearest = sorted(
        rows, key=lambda row: (abs((row[1].entry_date - line.line_date).days), row[1].id)
    )
    return [_ledger_item(journal_line, entry) for journal_line, entry in nearest[:limit]]


def _ledger_item(journal_line: JournalLine, entry: JournalEntry) -> LedgerItemOut:
    return LedgerItemOut(
        journal_line_id=journal_line.id,
        entry_id=entry.id,
        entry_number=entry.number,
        entry_date=entry.entry_date,
        description=entry.description,
        amount=_signed(journal_line),
    )


def match(session: Session, actor: Actor, line: StatementLine, journal_line_id: int) -> None:
    _require_unlocked(session, line)
    if line.journal_line_id is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This line is already matched")
    bank_account = session.scalars(
        select(BankAccount).where(BankAccount.id == line.bank_account_id)
    ).one()
    found = session.execute(
        select(JournalLine, JournalEntry)
        .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
        .where(JournalLine.id == journal_line_id)
    ).one_or_none()
    if found is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Ledger line not found")
    journal_line, entry = found
    if journal_line.account_id != bank_account.account_id or entry.status is not EntryStatus.POSTED:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "That is not a posted entry on this bank account",
        )
    if _signed(journal_line) != line.amount:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "The amounts differ, so these cannot be the same transaction",
        )
    taken = session.scalar(
        select(StatementLine.id).where(StatementLine.journal_line_id == journal_line.id)
    )
    if taken is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "That entry is already matched to another statement line"
        )
    line.journal_line_id = journal_line.id
    line.matched_at = utcnow_seconds()
    session.flush()
    audit(
        session,
        actor,
        "bank_statement.line_matched",
        "bank_statement_line",
        line.id,
        {"entry_number": entry.number, "amount": f"{line.amount:.4f}"},
    )


def unmatch(session: Session, actor: Actor, line: StatementLine) -> None:
    _require_unlocked(session, line)
    if line.journal_line_id is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This line is not matched")
    line.journal_line_id = None
    line.matched_at = None
    session.flush()
    audit(session, actor, "bank_statement.line_unmatched", "bank_statement_line", line.id)


def create_entry(
    session: Session, actor: Actor, line: StatementLine, account_id: int, description: str | None
) -> JournalEntry:
    """Posts a journal entry for a statement line that is not in the books, and matches it.

    Money in debits the bank and credits `account_id`; money out is the other way round.
    """
    _require_unlocked(session, line)
    if line.journal_line_id is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This line is already matched")
    bank_account = session.scalars(
        select(BankAccount).where(BankAccount.id == line.bank_account_id)
    ).one()
    if account_id == bank_account.account_id:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose an account other than the bank account"
        )
    amount = abs(line.amount)
    bank_side, other_side = ("debit", "credit") if line.amount > 0 else ("credit", "debit")
    body = JournalEntryIn(
        entry_date=line.line_date,
        description=description or line.description,
        reference=line.reference,
        lines=[
            JournalLineIn(account_id=bank_account.account_id, **{bank_side: amount}),
            JournalLineIn(account_id=account_id, **{other_side: amount}),
        ],
    )
    entry = journals.post_entry(session, actor, journals.create_draft(session, actor, body))
    match(session, actor, line, entry.lines[0].id)
    return entry


# --- Reading -------------------------------------------------------------------------


def to_lines_out(session: Session, lines: list[StatementLine]) -> list[StatementLineOut]:
    if not lines:
        return []
    locked_to = reconciled_to(session, lines[0].bank_account_id)
    matched_ids = [line.journal_line_id for line in lines if line.journal_line_id is not None]
    entries: dict[int, JournalEntry] = {}
    if matched_ids:
        entries = {
            journal_line_id: entry
            for journal_line_id, entry in session.execute(
                select(JournalLine.id, JournalEntry)
                .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
                .where(JournalLine.id.in_(matched_ids))
            )
        }
    out = []
    for line in lines:
        entry = entries.get(line.journal_line_id) if line.journal_line_id is not None else None
        out.append(
            StatementLineOut(
                id=line.id,
                line_date=line.line_date,
                description=line.description,
                reference=line.reference,
                amount=line.amount,
                locked=locked_to is not None and line.line_date <= locked_to,
                match=None
                if entry is None or line.journal_line_id is None
                else MatchedEntryOut(
                    journal_line_id=line.journal_line_id,
                    entry_id=entry.id,
                    entry_number=entry.number,
                    entry_date=entry.entry_date,
                    description=entry.description,
                ),
            )
        )
    return out


def list_lines(
    session: Session, bank_account_id: int, *, unmatched_only: bool, limit: int, offset: int
) -> tuple[list[StatementLineOut], int]:
    """Statement lines newest first, with the number of lines that match in total."""
    filters = [StatementLine.bank_account_id == bank_account_id]
    if unmatched_only:
        filters.append(StatementLine.journal_line_id.is_(None))
    total = session.scalar(select(func.count(StatementLine.id)).where(*filters)) or 0
    lines = session.scalars(
        select(StatementLine)
        .where(*filters)
        .order_by(StatementLine.line_date.desc(), StatementLine.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return to_lines_out(session, list(lines)), total
