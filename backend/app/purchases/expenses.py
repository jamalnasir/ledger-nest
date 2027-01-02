"""Expenses: things paid for on the spot, with no bill and nothing left owing."""

import hashlib
from datetime import date
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import utcnow_seconds
from app.ledger import journals, numbering
from app.ledger.common import Actor, audit
from app.ledger.dimensions import check_tags
from app.ledger.documents import tenant_money_places
from app.ledger.models import Account, AccountType, JournalEntry, JournalLine
from app.platform.limits import check_can_post_document
from app.projects.checks import check_project
from app.purchases.expense_schemas import (
    ExpenseIn,
    ExpenseLineOut,
    ExpenseOut,
    ExpenseSummaryOut,
)
from app.purchases.models import Expense, ExpenseLine, ExpenseStatus, Vendor
from app.purchases.settings import payable_account
from app.sales.models import TaxRate
from app.tax.calc import line_tax, purchase_postings

EXPENSE_SEQUENCE = "expense"
SOURCE_TYPE = "expense"
ZERO = Decimal(0)


def expense_label(expense: Expense) -> str:
    return numbering.label(EXPENSE_SEQUENCE, expense.number, expense)


def request_hash(body: ExpenseIn) -> str:
    return hashlib.sha256(body.model_dump_json().encode()).hexdigest()


def get_expense(session: Session, expense_id: int, *, lock: bool = False) -> Expense:
    statement = select(Expense).where(Expense.id == expense_id)
    if lock:
        statement = statement.with_for_update()
    expense = session.scalar(statement)
    if expense is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Expense not found")
    return expense


def find_by_idempotency_key(session: Session, key: str) -> Expense | None:
    return session.scalar(select(Expense).where(Expense.idempotency_key == key))


def _accounts(session: Session, body: ExpenseIn) -> tuple[Account, dict[int, Account]]:
    wanted = {body.paid_from_account_id} | {line.account_id for line in body.lines}
    found = {a.id: a for a in session.scalars(select(Account).where(Account.id.in_(wanted)))}
    source = found.get(body.paid_from_account_id)
    if source is None or not source.is_active:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose the account it was paid from"
        )
    # A bank or cash account, or a card: a liability that is paid off later.
    if source.type not in (AccountType.ASSET, AccountType.LIABILITY):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"{source.code} {source.name} is not a bank, cash or card account",
        )
    if source.id == payable_account(session).id:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "An expense is paid on the spot. For something still owed, enter a bill.",
        )
    for number, line in enumerate(body.lines, start=1):
        account = found.get(line.account_id)
        if account is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, f"Line {number} uses an unknown account"
            )
        if account.type not in (AccountType.EXPENSE, AccountType.ASSET):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"Line {number}: {account.code} {account.name} is not an expense or asset account",
            )
        if account.id == source.id:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"Line {number} uses the account the expense was paid from",
            )
    return source, found


def record_expense(
    session: Session,
    actor: Actor,
    body: ExpenseIn,
    *,
    idempotency_key: str | None = None,
    idempotency_hash: str | None = None,
) -> Expense:
    """Records an expense and posts it: the lines and the tax that can be claimed on one
    side, the account it was paid from on the other.
    """
    check_can_post_document(session, actor.tenant_id)
    source, _ = _accounts(session, body)
    vendor = None
    if body.vendor_id is not None:
        vendor = session.scalar(select(Vendor).where(Vendor.id == body.vendor_id))
        if vendor is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Vendor not found")
    check_tags(session, {body.branch_id}, {body.department_id})
    check_project(session, body.project_id)
    rate_ids = {line.tax_rate_id for line in body.lines if line.tax_rate_id is not None}
    rates = {
        r.id: r for r in session.scalars(select(TaxRate).where(TaxRate.id.in_(rate_ids))).unique()
    }
    if rate_ids - set(rates):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "A line uses an unknown tax rate"
        )
    places = tenant_money_places(session, actor.tenant_id)

    lines = []
    for number, line in enumerate(body.lines, start=1):
        rate = rates.get(line.tax_rate_id) if line.tax_rate_id is not None else None
        taxed = line_tax(
            rate, line.amount, places, inclusive=body.prices_include_tax, purchase=True
        )
        lines.append(
            ExpenseLine(
                line_no=number,
                description=line.description,
                account_id=line.account_id,
                tax_rate_id=line.tax_rate_id,
                tax_percent=taxed.percent,
                amount=taxed.amount,
                tax_amount=taxed.tax_amount,
                reverse_tax_amount=taxed.reverse_tax_amount,
            )
        )
    subtotal = sum((line.amount for line in lines), ZERO)
    tax_total = sum((line.tax_amount for line in lines), ZERO)
    total = subtotal + tax_total
    if total <= 0:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "The expense comes to nothing")

    expense = Expense(
        number=journals.next_number(session, EXPENSE_SEQUENCE),
        expense_date=body.expense_date,
        paid_from_account_id=source.id,
        vendor_id=vendor.id if vendor else None,
        payee=None if vendor else (body.payee or None),
        reference=body.reference or None,
        notes=body.notes or None,
        branch_id=body.branch_id,
        department_id=body.department_id,
        project_id=body.project_id,
        prices_include_tax=body.prices_include_tax,
        subtotal=subtotal,
        tax_total=tax_total,
        reverse_tax_total=sum((line.reverse_tax_amount for line in lines), ZERO),
        total=total,
        idempotency_key=idempotency_key,
        idempotency_hash=idempotency_hash,
        created_by_id=actor.user_id,
        lines=lines,
    )
    session.add(expense)
    session.flush()
    label = expense_label(expense)
    paid_to = vendor.name if vendor else expense.payee

    entry = JournalEntry(
        entry_date=expense.expense_date,
        description=(f"Expense {label}" + (f" paid to {paid_to}" if paid_to else ""))[:500],
        reference=expense.reference,
        source_type=SOURCE_TYPE,
        source_id=expense.id,
        created_by_id=actor.user_id,
        lines=[
            JournalLine(line_no=1, account_id=source.id, credit=total),
            *(
                JournalLine(
                    line_no=number,
                    account_id=account_id,
                    description=description,
                    **{("debit" if amount > 0 else "credit"): abs(amount)},
                )
                for number, (account_id, description, amount) in enumerate(
                    purchase_postings(lines, rates, places), start=2
                )
            ),
        ],
    )
    for journal_line in entry.lines:
        journal_line.branch_id = expense.branch_id
        journal_line.department_id = expense.department_id
    session.add(entry)
    session.flush()
    journals.post_entry(session, actor, entry)
    expense.journal_entry_id = entry.id
    session.flush()
    audit(
        session,
        actor,
        "expense.recorded",
        "expense",
        expense.id,
        {"number": label, "paid_to": paid_to, "total": f"{total:.4f}"},
    )
    return expense


def void_expense(session: Session, actor: Actor, expense: Expense, on: date) -> Expense:
    """Cancels an expense by reversing its journal entry."""
    if expense.status is not ExpenseStatus.POSTED or expense.journal_entry_id is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This expense is already void")
    label = expense_label(expense)
    entry = journals.get_entry(session, expense.journal_entry_id, lock=True)
    journals.reverse_entry(session, actor, entry, on, f"Void of expense {label}", document=True)
    expense.status = ExpenseStatus.VOID
    expense.voided_at = utcnow_seconds()
    session.flush()
    audit(
        session,
        actor,
        "expense.voided",
        "expense",
        expense.id,
        {"number": label, "total": f"{expense.total:.4f}", "entry_date": str(on)},
    )
    return expense


# --- Reading -------------------------------------------------------------------------


def _names(session: Session, expenses: list[Expense]) -> tuple[dict[int, str], dict[int, str]]:
    account_ids = {expense.paid_from_account_id for expense in expenses}
    vendor_ids = {expense.vendor_id for expense in expenses if expense.vendor_id is not None}
    accounts = {
        account_id: f"{code} {name}"
        for account_id, code, name in session.execute(
            select(Account.id, Account.code, Account.name).where(Account.id.in_(account_ids))
        )
    }
    vendors: dict[int, str] = {}
    if vendor_ids:
        vendors = {
            vendor_id: name
            for vendor_id, name in session.execute(
                select(Vendor.id, Vendor.name).where(Vendor.id.in_(vendor_ids))
            )
        }
    return accounts, vendors


def _summary_fields(
    expense: Expense, accounts: dict[int, str], vendors: dict[int, str]
) -> dict[str, object]:
    return {
        "id": expense.id,
        "number": expense.number,
        "status": expense.status,
        "expense_date": expense.expense_date,
        "paid_from_account_id": expense.paid_from_account_id,
        "paid_from_account_name": accounts.get(expense.paid_from_account_id, ""),
        "vendor_id": expense.vendor_id,
        "payee": vendors.get(expense.vendor_id) if expense.vendor_id else expense.payee,
        "reference": expense.reference,
        "subtotal": expense.subtotal,
        "tax_total": expense.tax_total,
        "total": expense.total,
    }


def to_expense_out(session: Session, expense: Expense) -> ExpenseOut:
    accounts, vendors = _names(session, [expense])
    return ExpenseOut(
        **_summary_fields(expense, accounts, vendors),
        notes=expense.notes,
        branch_id=expense.branch_id,
        department_id=expense.department_id,
        project_id=expense.project_id,
        prices_include_tax=expense.prices_include_tax,
        reverse_tax_total=expense.reverse_tax_total,
        journal_entry_id=expense.journal_entry_id,
        created_at=expense.created_at,
        voided_at=expense.voided_at,
        lines=[ExpenseLineOut.model_validate(line, from_attributes=True) for line in expense.lines],
    )


def list_expenses(
    session: Session,
    *,
    date_from: date | None,
    date_to: date | None,
    limit: int,
    offset: int,
) -> tuple[list[ExpenseSummaryOut], int]:
    """Expenses newest first, with the number that match in total."""
    filters = []
    if date_from is not None:
        filters.append(Expense.expense_date >= date_from)
    if date_to is not None:
        filters.append(Expense.expense_date <= date_to)
    total = session.scalar(select(func.count(Expense.id)).where(*filters)) or 0
    expenses = list(
        session.scalars(
            select(Expense)
            .where(*filters)
            .order_by(Expense.expense_date.desc(), Expense.id.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    accounts, vendors = _names(session, expenses)
    return [
        ExpenseSummaryOut(**_summary_fields(expense, accounts, vendors)) for expense in expenses
    ], total
