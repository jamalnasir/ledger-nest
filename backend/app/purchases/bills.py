"""Bills and vendor credits: drafts, posting to the ledger, voiding and credit."""

from collections.abc import Iterable
from datetime import date, timedelta
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.approvals.service import check_approved
from app.core.db import utcnow_seconds
from app.inventory import postings as stock_postings
from app.inventory import stock
from app.items.service import check_items
from app.ledger import exchange, journals, numbering
from app.ledger.approvals import check_second_person
from app.ledger.common import Actor, audit
from app.ledger.dimensions import check_tags
from app.ledger.documents import money_places, tenant_money_places
from app.ledger.models import Account, AccountType, JournalEntry, JournalLine
from app.platform.limits import check_can_post_document
from app.projects.checks import check_project
from app.purchases.models import (
    Bill,
    BillAllocation,
    BillKind,
    BillLine,
    BillStatus,
    CreditAllocation,
    PaymentStatus,
    Vendor,
    VendorPayment,
)
from app.purchases.schemas import (
    BillCreateIn,
    BillCreditOut,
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
from app.tax.calc import line_tax, purchase_postings
from app.tenancy.companies import active_company

SOURCE_TYPE = "bill"
ZERO = Decimal(0)
# For each kind: the number sequence, the prefix of the number, and what to call it.
KINDS: dict[BillKind, tuple[str, str, str]] = {
    BillKind.BILL: ("bill", "BILL", "bill"),
    BillKind.VENDOR_CREDIT: ("vendor_credit", "VC", "vendor credit"),
}


def bill_label(bill: Bill) -> str:
    return numbering.label(KINDS[bill.kind][0], bill.number, bill)


def _noun(bill: Bill) -> str:
    return KINDS[bill.kind][2]


def _increases_control_account(bill: Bill) -> bool:
    """Whether posting adds to what we owe: a bill does, a vendor credit takes away."""
    return bill.kind is BillKind.BILL


def get_bill(session: Session, bill_id: int, *, lock: bool = False) -> Bill:
    statement = select(Bill).where(Bill.id == bill_id)
    if lock:
        statement = statement.with_for_update()
    bill = session.scalar(statement)
    if bill is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bill not found")
    return bill


# --- What has been settled -----------------------------------------------------------


def paid_amounts(
    session: Session,
    bill_ids: Iterable[int] | None = None,
    *,
    as_of: date | None = None,
    base: bool = False,
) -> dict[int, Decimal]:
    """What has been paid on each bill, from payments that are not void.

    With `as_of`, only money put against the bill on or before that day counts.
    With `base`, the amounts are in the company's currency, not the bill's.
    """
    amount = BillAllocation.base_amount if base else BillAllocation.amount
    statement = (
        select(BillAllocation.bill_id, func.sum(amount))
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
        statement = statement.where(BillAllocation.allocated_on <= as_of)
    return {bill_id: amount for bill_id, amount in session.execute(statement)}


def credited_amounts(
    session: Session,
    bill_ids: Iterable[int] | None = None,
    *,
    as_of: date | None = None,
    by_vendor_credit: bool = False,
    base: bool = False,
) -> dict[int, Decimal]:
    """Credit applied: to each bill, or with `by_vendor_credit` from each vendor credit.

    A vendor credit with credit applied cannot be voided, so every allocation counts.
    """
    column = CreditAllocation.vendor_credit_id if by_vendor_credit else CreditAllocation.bill_id
    amount = CreditAllocation.amount
    if base:
        amount = (
            CreditAllocation.credit_base_amount
            if by_vendor_credit
            else CreditAllocation.base_amount
        )
    statement = select(column, func.sum(amount)).group_by(column)
    if bill_ids is not None:
        ids = list(bill_ids)
        if not ids:
            return {}
        statement = statement.where(column.in_(ids))
    if as_of is not None:
        statement = statement.where(CreditAllocation.allocated_on <= as_of)
    return {document_id: amount for document_id, amount in session.execute(statement)}


def check_allocations(
    session: Session,
    vendor: Vendor,
    wanted: dict[int, Decimal],
    available: Decimal,
    currency: str | None = None,
) -> dict[int, Bill]:
    """Checks that `wanted` (amounts by bill) can be put against the vendor's bills.

    Locks the bills, so two payments at once cannot both settle the same balance.
    """
    if sum(wanted.values(), ZERO) > available:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"Only {available:.2f} is available to put against bills"
        )
    bills = {
        bill.id: bill
        for bill in session.scalars(
            select(Bill).where(Bill.id.in_(wanted)).order_by(Bill.id).with_for_update()
        )
    }
    paid = paid_amounts(session, wanted)
    credited = credited_amounts(session, wanted)
    for bill_id, amount in wanted.items():
        bill = bills.get(bill_id)
        if bill is None or bill.vendor_id != vendor.id or bill.kind is not BillKind.BILL:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"One of the bills does not belong to {vendor.name}",
            )
        label = bill_label(bill)
        if bill.status is not BillStatus.POSTED or bill.payable_account_id is None:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"Bill {label} is {bill.status.value}, so it cannot be paid",
            )
        if bill.currency != currency:
            base = active_company(session).base_currency
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"Bill {label} is in {bill.currency or base}. It can be settled only in that "
                f"currency, not in {currency or base}.",
            )
        owed = bill.total - paid.get(bill_id, ZERO) - credited.get(bill_id, ZERO)
        if amount > owed:
            raise HTTPException(
                status.HTTP_409_CONFLICT, f"Bill {label} has only {owed:.2f} left to pay"
            )
    return bills


def settle_base(session: Session, bill: Bill, amount: Decimal, places: int) -> Decimal:
    """What settling `amount` of a bill takes off it in the company's currency.

    Call it before the allocation is saved: it reads what is still open.
    """
    if bill.exchange_rate is None:
        return amount
    paid = paid_amounts(session, [bill.id]).get(bill.id, ZERO)
    credited = credited_amounts(session, [bill.id]).get(bill.id, ZERO)
    paid_base = paid_amounts(session, [bill.id], base=True).get(bill.id, ZERO)
    credited_base = credited_amounts(session, [bill.id], base=True).get(bill.id, ZERO)
    return exchange.share(
        amount,
        bill.total - paid - credited,
        bill.base_total - paid_base - credited_base,
        bill.exchange_rate,
        places,
    )


# --- Drafts --------------------------------------------------------------------------


def _build_lines(
    session: Session, lines: list[BillLineIn], places: int, *, inclusive: bool = False
) -> list[BillLine]:
    account_ids = {line.account_id for line in lines}
    accounts = {
        a.id: a for a in session.scalars(select(Account).where(Account.id.in_(account_ids)))
    }
    rate_ids = {line.tax_rate_id for line in lines if line.tax_rate_id is not None}
    rates = {
        r.id: r for r in session.scalars(select(TaxRate).where(TaxRate.id.in_(rate_ids))).unique()
    }

    check_items(session, {line.item_id for line in lines})
    stock.check_warehouses(session, (line.warehouse_id for line in lines))
    # What is bought for stock is an asset until it is sold, whatever account was sent.
    tracked = stock.tracked_item_ids(session, (line.item_id for line in lines))
    inventory = stock.accounts(session).inventory if tracked else None
    built = []
    for number, line in enumerate(lines, start=1):
        account = inventory if line.item_id in tracked else accounts.get(line.account_id)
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
        taxed = line_tax(
            rate, line.quantity * line.unit_price, places, inclusive=inclusive, purchase=True
        )
        built.append(
            BillLine(
                line_no=number,
                description=line.description,
                quantity=line.quantity,
                unit_price=line.unit_price,
                account_id=account.id,
                tax_rate_id=None if rate is None else rate.id,
                item_id=line.item_id,
                warehouse_id=line.warehouse_id,
                tax_percent=taxed.percent,
                amount=taxed.amount,
                tax_amount=taxed.tax_amount,
                reverse_tax_amount=taxed.reverse_tax_amount,
            )
        )
    return built


def _set_totals(bill: Bill) -> None:
    bill.subtotal = sum((line.amount for line in bill.lines), ZERO)
    bill.tax_total = sum((line.tax_amount for line in bill.lines), ZERO)
    bill.total = bill.subtotal + bill.tax_total
    bill.reverse_tax_total = sum((line.reverse_tax_amount for line in bill.lines), ZERO)


def _apply(session: Session, actor: Actor, bill: Bill, body: BillIn, *, new: bool) -> None:
    vendor = get_vendor(session, body.vendor_id)
    # A draft made while the vendor was active can still be saved after that changes.
    if not vendor.is_active and (new or bill.vendor_id != vendor.id):
        raise HTTPException(status.HTTP_409_CONFLICT, f"{vendor.name} is inactive")
    currency, rate = exchange.document_currency(session, body.currency, body.exchange_rate)
    places = money_places(currency) if currency else tenant_money_places(session, actor.tenant_id)
    lines = _build_lines(session, body.lines, places, inclusive=body.prices_include_tax)

    bill.vendor_id = vendor.id
    bill.currency, bill.exchange_rate = currency, rate
    bill.bill_date = body.bill_date
    if bill.kind is BillKind.BILL:
        bill.due_date = body.due_date or body.bill_date + timedelta(days=vendor.payment_terms_days)
    else:
        bill.due_date = body.bill_date  # nothing falls due on a vendor credit
    bill.reference = body.reference or None
    bill.notes = body.notes or None
    check_tags(session, {body.branch_id}, {body.department_id})
    bill.branch_id = body.branch_id
    bill.department_id = body.department_id
    check_project(session, body.project_id)
    bill.project_id = body.project_id
    bill.prices_include_tax = body.prices_include_tax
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
    kind = body.kind if isinstance(body, BillCreateIn) else BillKind.BILL
    bill = Bill(kind=kind, created_by_id=actor.user_id)
    _apply(session, actor, bill, body, new=True)
    return bill


def _require_draft(bill: Bill) -> None:
    if bill.status is not BillStatus.DRAFT:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Only a draft {_noun(bill)} can be changed or deleted. Void a posted one instead.",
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
            Bill.kind == bill.kind,
            Bill.reference == bill.reference,
            Bill.status == BillStatus.POSTED,
            Bill.id != bill.id,
        )
    )
    if earlier is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"{vendor.name}'s reference {bill.reference} is already posted as "
            f"{bill_label(earlier)}",
        )


def post_bill(session: Session, actor: Actor, bill: Bill) -> Bill:
    """Gives a draft the next number of its kind and posts its journal entry.

    A bill credits accounts payable with its total, and debits each line's expense or
    asset account and the tax accounts. Tax on a bill is tax that can be claimed back, so
    it reduces the balance of the tax rate's account. A vendor credit is the same entry
    the other way round. Lines that buy stock debit inventory and put the goods in the
    warehouse at what they cost.
    """
    noun = _noun(bill)
    if bill.status is not BillStatus.DRAFT:
        raise HTTPException(status.HTTP_409_CONFLICT, f"This {noun} is already posted")
    check_second_person(session, actor, bill.created_by_id, noun)
    if bill.total <= 0:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"With a total of zero, this {noun} cannot be posted",
        )
    # Locking the vendor makes two postings of the same vendor invoice wait for each other.
    vendor = get_vendor(session, bill.vendor_id, lock=True)
    check_can_post_document(session, actor.tenant_id)
    check_approved(
        session,
        bill.kind.value,
        bill.id,
        exchange.to_base(
            bill.total, bill.exchange_rate, tenant_money_places(session, actor.tenant_id)
        ),
    )
    _check_not_entered_before(session, bill, vendor)
    payable = payable_account(session)
    if any(line.account_id == payable.id for line in bill.lines):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "A line cannot use the accounts payable account",
        )
    rate_ids = {line.tax_rate_id for line in bill.lines if line.tax_rate_id is not None}
    rates = {
        r.id: r for r in session.scalars(select(TaxRate).where(TaxRate.id.in_(rate_ids))).unique()
    }
    base_places = tenant_money_places(session, actor.tenant_id)
    places = money_places(bill.currency) if bill.currency else base_places

    bill.number = journals.next_number(session, KINDS[bill.kind][0])
    label = bill_label(bill)

    stock_bought = stock_postings.prepare_purchase(session, bill)
    amounts = purchase_postings(bill.lines, rates, places)
    stock_lines = stock_postings.post_purchase(
        session, bill, stock_bought, rates, label, places, base_places
    )

    # The control account (payables) takes the total on one side, the lines the other.
    control_side, line_side = ("credit", "debit")
    if not _increases_control_account(bill):
        control_side, line_side = line_side, control_side
    entry = JournalEntry(
        entry_date=bill.bill_date,
        description=f"{noun.capitalize()} {label} from {vendor.name}"[:500],
        reference=bill.reference,
        source_type=SOURCE_TYPE,
        source_id=bill.id,
        created_by_id=actor.user_id,
        lines=[
            JournalLine(line_no=1, account_id=payable.id, **{control_side: bill.total}),
            *(
                JournalLine(
                    line_no=number,
                    account_id=account_id,
                    description=description,
                    **{(line_side if amount > 0 else control_side): abs(amount)},
                )
                for number, (account_id, description, amount) in enumerate(amounts, start=2)
            ),
            *(
                JournalLine(
                    line_no=number,
                    account_id=posting.account_id,
                    description=posting.description,
                    debit=posting.debit,
                    credit=posting.credit,
                )
                for number, posting in enumerate(stock_lines, start=len(amounts) + 2)
            ),
        ],
    )
    bill.base_total = bill.total
    if bill.currency is not None and bill.exchange_rate is not None:
        bill.base_total = exchange.convert_entry(
            entry,
            entry.lines[0],
            bill.currency,
            bill.exchange_rate,
            base_places,
            base_only=len(stock_lines),
        )
    for journal_line in entry.lines:
        journal_line.branch_id = bill.branch_id
        journal_line.department_id = bill.department_id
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
        f"{bill.kind.value}.posted",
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
    """Cancels a posted document by reversing its journal entry. The number is not reused."""
    noun = _noun(bill)
    if bill.status is not BillStatus.POSTED or bill.journal_entry_id is None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Only a posted {noun} can be voided")
    if bill.kind is BillKind.VENDOR_CREDIT:
        if credited_amounts(session, [bill.id], by_vendor_credit=True):
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "This vendor credit is applied to bills. Take it off those bills first.",
            )
    elif paid_amounts(session, [bill.id]) or credited_amounts(session, [bill.id]):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This bill has payments or credit against it. Remove those first.",
        )
    label = bill_label(bill)
    stock.undo_source(session, SOURCE_TYPE, bill.id, on)
    entry = journals.get_entry(session, bill.journal_entry_id, lock=True)
    journals.reverse_entry(session, actor, entry, on, f"Void of {noun} {label}", document=True)
    bill.status = BillStatus.VOID
    bill.voided_at = utcnow_seconds()
    session.flush()
    audit(
        session,
        actor,
        f"{bill.kind.value}.voided",
        "bill",
        bill.id,
        {"number": label, "total": f"{bill.total:.4f}", "entry_date": str(on)},
    )
    return bill


# --- Applying a vendor credit ----------------------------------------------------------


def _require_posted_vendor_credit(vendor_credit: Bill) -> None:
    if vendor_credit.kind is not BillKind.VENDOR_CREDIT:
        raise HTTPException(status.HTTP_409_CONFLICT, "This is not a vendor credit")
    if vendor_credit.status is not BillStatus.POSTED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only a posted vendor credit can be applied")


def apply_credit(
    session: Session, actor: Actor, vendor_credit: Bill, wanted: dict[int, Decimal], on: date
) -> None:
    """Puts some or all of a vendor credit against the vendor's bills.

    Both documents are already in accounts payable, so nothing is posted, unless they
    are in a foreign currency and were booked at different rates: the difference is
    then an exchange gain or loss.
    """
    _require_posted_vendor_credit(vendor_credit)
    vendor = get_vendor(session, vendor_credit.vendor_id)
    applied = credited_amounts(session, [vendor_credit.id], by_vendor_credit=True)
    remaining = vendor_credit.total - applied.get(vendor_credit.id, ZERO)
    bills = check_allocations(session, vendor, wanted, remaining, vendor_credit.currency)
    applied_base = credited_amounts(session, [vendor_credit.id], by_vendor_credit=True, base=True)
    remaining_base = vendor_credit.base_total - applied_base.get(vendor_credit.id, ZERO)
    places = tenant_money_places(session, actor.tenant_id)
    applied_on = max(on, vendor_credit.bill_date)
    label = bill_label(vendor_credit)
    existing = {
        allocation.bill_id: allocation
        for allocation in session.scalars(
            select(CreditAllocation).where(CreditAllocation.vendor_credit_id == vendor_credit.id)
        )
    }
    differences: list[tuple[Bill, Decimal]] = []
    for bill_id, amount in wanted.items():
        bill = bills[bill_id]
        settled = settle_base(session, bill, amount, places)
        used = exchange.share(
            amount, remaining, remaining_base, vendor_credit.exchange_rate, places
        )
        remaining, remaining_base = remaining - amount, remaining_base - used
        # Payables are debited when the bill was booked at more than the credit gives.
        differences.append((bill, settled - used))
        if bill_id in existing:
            existing[bill_id].amount += amount
            existing[bill_id].base_amount += settled
            existing[bill_id].credit_base_amount += used
        else:
            session.add(
                CreditAllocation(
                    vendor_credit_id=vendor_credit.id,
                    bill_id=bill_id,
                    amount=amount,
                    base_amount=settled,
                    credit_base_amount=used,
                    allocated_on=applied_on,
                )
            )
    session.flush()
    for bill, difference in differences:
        if difference and bill.payable_account_id is not None:
            exchange.post_difference(
                session,
                actor,
                on=applied_on,
                control_account_id=bill.payable_account_id,
                control_debit=difference,
                description=f"Exchange difference: vendor credit {label} applied to bill "
                f"{bill_label(bill)}",
                source_type=SOURCE_TYPE,
                source_id=vendor_credit.id,
            )
    audit(
        session,
        actor,
        "vendor_credit.applied",
        "bill",
        vendor_credit.id,
        {
            "number": bill_label(vendor_credit),
            "bills": {bill_label(bills[i]): f"{a:.4f}" for i, a in wanted.items()},
        },
    )


def unapply_credit(session: Session, actor: Actor, vendor_credit: Bill, bill_id: int) -> None:
    """Takes a vendor credit off one bill, which is owed again."""
    _require_posted_vendor_credit(vendor_credit)
    allocation = session.scalar(
        select(CreditAllocation).where(
            CreditAllocation.vendor_credit_id == vendor_credit.id,
            CreditAllocation.bill_id == bill_id,
        )
    )
    if allocation is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "This vendor credit is not applied to that bill"
        )
    audit(
        session,
        actor,
        "vendor_credit.unapplied",
        "bill",
        vendor_credit.id,
        {
            "number": bill_label(vendor_credit),
            "bill_id": bill_id,
            "amount": f"{allocation.amount:.4f}",
        },
    )
    # An exchange difference posted when the credit was applied is taken back.
    difference = allocation.base_amount - allocation.credit_base_amount
    bill = get_bill(session, bill_id)
    session.delete(allocation)
    session.flush()
    if difference and bill.payable_account_id is not None:
        exchange.post_difference(
            session,
            actor,
            on=utcnow_seconds().date(),
            control_account_id=bill.payable_account_id,
            control_debit=-difference,
            description=f"Exchange difference undone: vendor credit {bill_label(vendor_credit)} "
            f"taken off bill {bill_label(bill)}",
            source_type=SOURCE_TYPE,
            source_id=vendor_credit.id,
        )


# --- Reading -------------------------------------------------------------------------


def _summary_fields(bill: Bill, vendor_name: str, paid: Decimal, credited: Decimal) -> dict:  # type: ignore[type-arg]
    open_amount = bill.total - paid - credited
    return {
        "id": bill.id,
        "kind": bill.kind,
        "number": bill.number,
        "status": bill.status,
        "vendor_id": bill.vendor_id,
        "vendor_name": vendor_name,
        "bill_date": bill.bill_date,
        "due_date": bill.due_date,
        "reference": bill.reference,
        "branch_id": bill.branch_id,
        "department_id": bill.department_id,
        "project_id": bill.project_id,
        "prices_include_tax": bill.prices_include_tax,
        "reverse_tax_total": bill.reverse_tax_total,
        "subtotal": bill.subtotal,
        "tax_total": bill.tax_total,
        "total": bill.total,
        "currency": bill.currency,
        "exchange_rate": bill.exchange_rate,
        "base_total": bill.base_total,
        "amount_paid": paid,
        "amount_credited": credited,
        "balance": open_amount if bill.status is BillStatus.POSTED else ZERO,
    }


def _vendor_names(session: Session, vendor_ids: set[int]) -> dict[int, str]:
    if not vendor_ids:
        return {}
    rows = session.execute(select(Vendor.id, Vendor.name).where(Vendor.id.in_(vendor_ids)))
    return dict(rows.all())


def to_summaries(session: Session, bills: list[Bill]) -> list[BillSummaryOut]:
    names = _vendor_names(session, {bill.vendor_id for bill in bills})
    ids = [bill.id for bill in bills]
    paid = paid_amounts(session, ids)
    credited = credited_amounts(session, ids)
    applied = credited_amounts(session, ids, by_vendor_credit=True)
    return [
        BillSummaryOut(
            **_summary_fields(
                bill,
                names[bill.vendor_id],
                paid.get(bill.id, ZERO),
                (credited if bill.kind is BillKind.BILL else applied).get(bill.id, ZERO),
            )
        )
        for bill in bills
    ]


def _credits(session: Session, bill: Bill) -> list[BillCreditOut]:
    """For a bill, the vendor credits applied to it; for a vendor credit, its bills."""
    if bill.kind is BillKind.BILL:
        mine, other = CreditAllocation.bill_id, CreditAllocation.vendor_credit_id
    else:
        mine, other = CreditAllocation.vendor_credit_id, CreditAllocation.bill_id
    rows = session.execute(
        select(Bill.id, Bill.number, CreditAllocation.allocated_on, CreditAllocation.amount)
        .join(CreditAllocation, other == Bill.id)
        .where(mine == bill.id)
        .order_by(CreditAllocation.allocated_on, CreditAllocation.id)
    ).all()
    return [
        BillCreditOut(
            bill_id=row.id, number=row.number, allocated_on=row.allocated_on, amount=row.amount
        )
        for row in rows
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
    credits = _credits(session, bill)
    return BillOut(
        **_summary_fields(
            bill,
            vendor.name,
            sum((row.amount for row in payments), ZERO),
            sum((credit.amount for credit in credits), ZERO),
        ),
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
                item_id=line.item_id,
                warehouse_id=line.warehouse_id,
                tax_percent=line.tax_percent,
                amount=line.amount,
                tax_amount=line.tax_amount,
                reverse_tax_amount=line.reverse_tax_amount,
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
        credits=credits,
    )


def list_bills(
    session: Session,
    *,
    kind: BillKind | None,
    bill_status: BillStatus | None,
    vendor_id: int | None,
    limit: int,
    offset: int,
) -> tuple[list[BillSummaryOut], int]:
    """Documents newest first, with the number that match in total."""
    filters = []
    if kind is not None:
        filters.append(Bill.kind == kind)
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
    """A vendor's posted bills that are not fully settled, the oldest due date first."""
    bills = session.scalars(
        select(Bill)
        .where(
            Bill.vendor_id == vendor_id,
            Bill.kind == BillKind.BILL,
            Bill.status == BillStatus.POSTED,
        )
        .order_by(Bill.due_date, Bill.id)
    ).all()
    return [s for s in to_summaries(session, list(bills)) if s.balance > 0]
