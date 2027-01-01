"""Bills from vendors: drafts, posting to the ledger and voiding."""

from collections.abc import Iterable
from datetime import date, timedelta
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import utcnow_seconds
from app.ledger import journals
from app.ledger.common import Actor, audit
from app.ledger.documents import document_label, round_money, tenant_money_places
from app.ledger.models import Account, AccountType, JournalEntry, JournalLine
from app.purchases.models import (
    Bill,
    BillAllocation,
    BillLine,
    BillStatus,
    PaymentStatus,
    Vendor,
    VendorPayment,
)
from app.purchases.schemas import (
    BillIn,
    BillLineIn,
    BillLineOut,
    BillOut,
    BillPaymentOut,
    BillSummaryOut,
)
from app.purchases.settings import payable_account
from app.purchases.vendors import get_vendor
from app.sales.models import TaxRate

BILL_SEQUENCE = "bill"
SOURCE_TYPE = "bill"


def bill_label(bill: Bill) -> str:
    return document_label("BILL", bill.number)


def get_bill(session: Session, bill_id: int, *, lock: bool = False) -> Bill:
    statement = select(Bill).where(Bill.id == bill_id)
    if lock:
        statement = statement.with_for_update()
    bill = session.scalar(statement)
    if bill is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bill not found")
    return bill


def paid_amounts(
    session: Session, bill_ids: Iterable[int] | None = None, *, as_of: date | None = None
) -> dict[int, Decimal]:
    """What has been paid on each bill, from payments that are not void.

    With `as_of`, only payments dated on or before that day count.
    """
    statement = (
        select(BillAllocation.bill_id, func.sum(BillAllocation.amount))
        .join(VendorPayment, VendorPayment.id == BillAllocation.payment_id)
        .where(VendorPayment.status == PaymentStatus.POSTED)
        .group_by(BillAllocation.bill_id)
    )
    if bill_ids is not None:
        ids = list(bill_ids)
        if not ids:
            return {}
        statement = statement.where(BillAllocation.bill_id.in_(ids))
    if as_of is not None:
        statement = statement.where(VendorPayment.payment_date <= as_of)
    return {bill_id: amount for bill_id, amount in session.execute(statement)}


# --- Drafts --------------------------------------------------------------------------


def _build_lines(session: Session, lines: list[BillLineIn], places: int) -> list[BillLine]:
    account_ids = {line.account_id for line in lines}
    accounts = {
        a.id: a for a in session.scalars(select(Account).where(Account.id.in_(account_ids)))
    }
    rate_ids = {line.tax_rate_id for line in lines if line.tax_rate_id is not None}
    rates = {r.id: r for r in session.scalars(select(TaxRate).where(TaxRate.id.in_(rate_ids)))}

    built = []
    for number, line in enumerate(lines, start=1):
        account = accounts.get(line.account_id)
        if account is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, f"Line {number} uses an unknown account"
            )
        if account.type not in (AccountType.EXPENSE, AccountType.ASSET):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"Line {number}: {account.code} {account.name} is not an expense or asset account",
            )
        rate = None
        if line.tax_rate_id is not None:
            rate = rates.get(line.tax_rate_id)
            if rate is None:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT,
                    f"Line {number} uses an unknown tax rate",
                )
        amount = round_money(line.quantity * line.unit_price, places)
        percent = Decimal(0) if rate is None else rate.rate
        built.append(
            BillLine(
                line_no=number,
                description=line.description,
                quantity=line.quantity,
                unit_price=line.unit_price,
                account_id=account.id,
                tax_rate_id=None if rate is None else rate.id,
                tax_percent=percent,
                amount=amount,
                tax_amount=round_money(amount * percent / 100, places),
            )
        )
    return built


def _set_totals(bill: Bill) -> None:
    bill.subtotal = sum((line.amount for line in bill.lines), Decimal(0))
    bill.tax_total = sum((line.tax_amount for line in bill.lines), Decimal(0))
    bill.total = bill.subtotal + bill.tax_total


def _apply(session: Session, actor: Actor, bill: Bill, body: BillIn, *, new: bool) -> None:
    vendor = get_vendor(session, body.vendor_id)
    # A draft made while the vendor was active can still be saved after that changes.
    if not vendor.is_active and (new or bill.vendor_id != vendor.id):
        raise HTTPException(status.HTTP_409_CONFLICT, f"{vendor.name} is inactive")
    places = tenant_money_places(session, actor.tenant_id)
    lines = _build_lines(session, body.lines, places)

    bill.vendor_id = vendor.id
    bill.bill_date = body.bill_date
    bill.due_date = body.due_date or body.bill_date + timedelta(days=vendor.payment_terms_days)
    bill.reference = body.reference or None
    bill.notes = body.notes or None
    if new:
        session.add(bill)
    else:
        # Remove the old lines first, so the new ones can reuse their line numbers.
        bill.lines.clear()
        session.flush()
    bill.lines.extend(lines)
    _set_totals(bill)
    session.flush()


def create_draft(session: Session, actor: Actor, body: BillIn) -> Bill:
    bill = Bill(created_by_id=actor.user_id)
    _apply(session, actor, bill, body, new=True)
    return bill


def _require_draft(bill: Bill) -> None:
    if bill.status is not BillStatus.DRAFT:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Only a draft bill can be changed or deleted. Void a posted bill instead.",
        )


def update_draft(session: Session, actor: Actor, bill: Bill, body: BillIn) -> Bill:
    _require_draft(bill)
    _apply(session, actor, bill, body, new=False)
    return bill


def delete_draft(session: Session, bill: Bill) -> None:
    _require_draft(bill)
    session.delete(bill)


# --- Posting and voiding -------------------------------------------------------------


def _check_not_entered_before(session: Session, bill: Bill, vendor: Vendor) -> None:
    """A vendor's invoice number can be posted once, so the same bill is not paid twice."""
    if bill.reference is None:
        return
    earlier = session.scalar(
        select(Bill).where(
            Bill.vendor_id == bill.vendor_id,
            Bill.reference == bill.reference,
            Bill.status == BillStatus.POSTED,
            Bill.id != bill.id,
        )
    )
    if earlier is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"{vendor.name}'s invoice {bill.reference} is already posted as {bill_label(earlier)}",
        )


def post_bill(session: Session, actor: Actor, bill: Bill) -> Bill:
    """Gives a draft the next bill number and posts its journal entry.

    The entry debits each line's expense or asset account and the tax accounts, and
    credits accounts payable with the bill total. Tax on a bill is tax that can be
    claimed back, so it reduces the balance of the tax rate's account.
    """
    if bill.status is not BillStatus.DRAFT:
        raise HTTPException(status.HTTP_409_CONFLICT, "This bill is already posted")
    if bill.total <= 0:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "A bill with a total of zero cannot be posted",
        )
    # Locking the vendor makes two postings of the same vendor invoice wait for each other.
    vendor = get_vendor(session, bill.vendor_id, lock=True)
    _check_not_entered_before(session, bill, vendor)
    payable = payable_account(session)
    if any(line.account_id == payable.id for line in bill.lines):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "A bill line cannot use the accounts payable account",
        )
    rate_ids = {line.tax_rate_id for line in bill.lines if line.tax_rate_id is not None}
    tax_accounts = dict(
        session.execute(
            select(TaxRate.id, TaxRate.account_id).where(TaxRate.id.in_(rate_ids))
        ).all()
    )

    bill.number = journals.next_number(session, BILL_SEQUENCE)
    label = bill_label(bill)

    debits: list[tuple[int, str | None, Decimal]] = [
        (line.account_id, line.description, line.amount) for line in bill.lines if line.amount
    ]
    tax_by_account: dict[int, Decimal] = {}
    for line in bill.lines:
        if line.tax_amount and line.tax_rate_id is not None:
            account_id = tax_accounts[line.tax_rate_id]
            tax_by_account[account_id] = (
                tax_by_account.get(account_id, Decimal(0)) + line.tax_amount
            )
    debits += [(account_id, "Tax", amount) for account_id, amount in tax_by_account.items()]

    entry = JournalEntry(
        entry_date=bill.bill_date,
        description=f"Bill {label} from {vendor.name}"[:500],
        reference=bill.reference,
        source_type=SOURCE_TYPE,
        source_id=bill.id,
        created_by_id=actor.user_id,
        lines=[
            *(
                JournalLine(
                    line_no=number, account_id=account_id, description=description, debit=amount
                )
                for number, (account_id, description, amount) in enumerate(debits, start=1)
            ),
            JournalLine(line_no=len(debits) + 1, account_id=payable.id, credit=bill.total),
        ],
    )
    session.add(entry)
    session.flush()
    journals.post_entry(session, actor, entry)

    bill.status = BillStatus.POSTED
    bill.payable_account_id = payable.id
    bill.journal_entry_id = entry.id
    bill.posted_at = utcnow_seconds()
    session.flush()
    audit(
        session,
        actor,
        "bill.posted",
        "bill",
        bill.id,
        {
            "number": label,
            "vendor": vendor.name,
            "bill_date": str(bill.bill_date),
            "total": f"{bill.total:.4f}",
        },
    )
    return bill


def void_bill(session: Session, actor: Actor, bill: Bill, on: date) -> Bill:
    """Cancels a posted bill by reversing its journal entry. The number is not reused."""
    if bill.status is not BillStatus.POSTED or bill.journal_entry_id is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only a posted bill can be voided")
    if paid_amounts(session, [bill.id]):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This bill has payments against it. Void those payments first.",
        )
    label = bill_label(bill)
    entry = journals.get_entry(session, bill.journal_entry_id, lock=True)
    journals.reverse_entry(session, actor, entry, on, f"Void of bill {label}", document=True)
    bill.status = BillStatus.VOID
    bill.voided_at = utcnow_seconds()
    session.flush()
    audit(
        session,
        actor,
        "bill.voided",
        "bill",
        bill.id,
        {"number": label, "total": f"{bill.total:.4f}", "entry_date": str(on)},
    )
    return bill


# --- Reading -------------------------------------------------------------------------


def _summary_fields(bill: Bill, vendor_name: str, paid: Decimal) -> dict:  # type: ignore[type-arg]
    owed = bill.total - paid if bill.status is BillStatus.POSTED else Decimal(0)
    return {
        "id": bill.id,
        "number": bill.number,
        "status": bill.status,
        "vendor_id": bill.vendor_id,
        "vendor_name": vendor_name,
        "bill_date": bill.bill_date,
        "due_date": bill.due_date,
        "reference": bill.reference,
        "subtotal": bill.subtotal,
        "tax_total": bill.tax_total,
        "total": bill.total,
        "amount_paid": paid,
        "balance": owed,
    }


def _vendor_names(session: Session, vendor_ids: set[int]) -> dict[int, str]:
    if not vendor_ids:
        return {}
    rows = session.execute(select(Vendor.id, Vendor.name).where(Vendor.id.in_(vendor_ids)))
    return dict(rows.all())


def to_summaries(session: Session, bills: list[Bill]) -> list[BillSummaryOut]:
    names = _vendor_names(session, {bill.vendor_id for bill in bills})
    paid = paid_amounts(session, [bill.id for bill in bills])
    return [
        BillSummaryOut(
            **_summary_fields(bill, names[bill.vendor_id], paid.get(bill.id, Decimal(0)))
        )
        for bill in bills
    ]


def to_bill_out(session: Session, bill: Bill) -> BillOut:
    vendor = get_vendor(session, bill.vendor_id)
    payments = session.execute(
        select(
            VendorPayment.id,
            VendorPayment.number,
            VendorPayment.payment_date,
            BillAllocation.amount,
        )
        .join(BillAllocation, BillAllocation.payment_id == VendorPayment.id)
        .where(
            BillAllocation.bill_id == bill.id,
            VendorPayment.status == PaymentStatus.POSTED,
        )
        .order_by(VendorPayment.payment_date, VendorPayment.id)
    ).all()
    paid = sum((row.amount for row in payments), Decimal(0))
    return BillOut(
        **_summary_fields(bill, vendor.name, paid),
        notes=bill.notes,
        journal_entry_id=bill.journal_entry_id,
        created_at=bill.created_at,
        posted_at=bill.posted_at,
        voided_at=bill.voided_at,
        lines=[
            BillLineOut(
                id=line.id,
                line_no=line.line_no,
                description=line.description,
                quantity=line.quantity,
                unit_price=line.unit_price,
                account_id=line.account_id,
                tax_rate_id=line.tax_rate_id,
                tax_percent=line.tax_percent,
                amount=line.amount,
                tax_amount=line.tax_amount,
            )
            for line in bill.lines
        ],
        payments=[
            BillPaymentOut(
                payment_id=row.id,
                number=row.number,
                payment_date=row.payment_date,
                amount=row.amount,
            )
            for row in payments
        ],
    )


def list_bills(
    session: Session,
    *,
    bill_status: BillStatus | None,
    vendor_id: int | None,
    limit: int,
    offset: int,
) -> tuple[list[BillSummaryOut], int]:
    """Bills newest first, with the number of bills that match in total."""
    filters = []
    if bill_status is not None:
        filters.append(Bill.status == bill_status)
    if vendor_id is not None:
        filters.append(Bill.vendor_id == vendor_id)
    total = session.scalar(select(func.count(Bill.id)).where(*filters)) or 0
    bills = session.scalars(
        select(Bill)
        .where(*filters)
        .order_by(Bill.bill_date.desc(), Bill.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return to_summaries(session, list(bills)), total


def open_bills(session: Session, vendor_id: int) -> list[BillSummaryOut]:
    """A vendor's posted bills that are not fully paid, the oldest due date first."""
    bills = session.scalars(
        select(Bill)
        .where(Bill.vendor_id == vendor_id, Bill.status == BillStatus.POSTED)
        .order_by(Bill.due_date, Bill.id)
    ).all()
    return [s for s in to_summaries(session, list(bills)) if s.balance > 0]
