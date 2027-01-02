"""Payments made to vendors."""

import hashlib
from datetime import date
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import utcnow_seconds
from app.ledger import exchange, journals, numbering
from app.ledger.common import Actor, audit
from app.ledger.documents import tenant_money_places
from app.ledger.models import Account, AccountType, JournalEntry, JournalLine
from app.purchases.bills import bill_label, check_allocations, settle_base
from app.purchases.models import (
    Bill,
    BillAllocation,
    PaymentStatus,
    Vendor,
    VendorPayment,
)
from app.purchases.schemas import AllocationOut, PaymentIn, PaymentOut, PaymentSummaryOut
from app.purchases.settings import payable_account
from app.purchases.vendors import get_vendor

PAYMENT_SEQUENCE = "vendor_payment"
SOURCE_TYPE = "vendor_payment"
ZERO = Decimal(0)
# Money paid is a credit to the bank and a debit to payables. When a payment gives less
# of the company's currency than the bill was booked at, payables are debited with the
# difference, and that is a gain.
MONEY_SIDE, CONTROL_SIDE, SIGN = "credit", "debit", -1


def payment_label(payment: VendorPayment) -> str:
    return numbering.label(PAYMENT_SEQUENCE, payment.number, payment)


def request_hash(body: PaymentIn) -> str:
    return hashlib.sha256(body.model_dump_json().encode()).hexdigest()


def get_payment(session: Session, payment_id: int, *, lock: bool = False) -> VendorPayment:
    statement = select(VendorPayment).where(VendorPayment.id == payment_id)
    if lock:
        statement = statement.with_for_update()
    payment = session.scalar(statement)
    if payment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Payment not found")
    return payment


def find_by_idempotency_key(session: Session, key: str) -> VendorPayment | None:
    return session.scalar(select(VendorPayment).where(VendorPayment.idempotency_key == key))


def _allocated(payment: VendorPayment) -> Decimal:
    return sum((allocation.amount for allocation in payment.allocations), ZERO)


def record_payment(
    session: Session,
    actor: Actor,
    body: PaymentIn,
    *,
    idempotency_key: str | None = None,
    idempotency_hash: str | None = None,
) -> VendorPayment:
    """Records a payment to a vendor and posts it to the ledger.

    The entry debits accounts payable and credits the account the money came out of.
    The part not put against a bill stays with the vendor as credit: a prepayment.
    """
    vendor = get_vendor(session, body.vendor_id)
    source = session.scalar(select(Account).where(Account.id == body.payment_account_id))
    if source is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Payment account not found")
    if source.type is not AccountType.ASSET:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "A payment comes out of an asset account, such as a bank account",
        )

    currency, rate = exchange.document_currency(session, body.currency, body.exchange_rate)
    places = tenant_money_places(session, actor.tenant_id)
    wanted = {allocation.bill_id: allocation.amount for allocation in body.allocations}
    bills = check_allocations(session, vendor, wanted, body.amount, currency)
    base_amount = exchange.to_base(body.amount, rate, places)
    # For each control account: the amount in the payment's currency and in the company's.
    control_amounts: dict[int, tuple[Decimal, Decimal]] = {}

    def add(account_id: int, amount: Decimal, base: Decimal) -> None:
        foreign, so_far = control_amounts.get(account_id, (ZERO, ZERO))
        control_amounts[account_id] = (foreign + amount, so_far + base)

    # For each bill: what it is relieved of, and what the payment gives, in the
    # company's currency. They differ when the two were booked at different rates.
    parts: dict[int, tuple[Decimal, Decimal]] = {}
    left, left_base = body.amount, base_amount
    for bill_id, amount in wanted.items():
        given = exchange.share(amount, left, left_base, rate, places)
        left, left_base = left - amount, left_base - given
        parts[bill_id] = (settle_base(session, bills[bill_id], amount, places), given)
        account_id = bills[bill_id].payable_account_id
        if account_id is not None:
            add(account_id, amount, given)
    if left:
        add(payable_account(session).id, left, left_base)
    if source.id in control_amounts:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "The money cannot come out of the accounts payable account",
        )

    payment = VendorPayment(
        vendor_id=vendor.id,
        number=journals.next_number(session, PAYMENT_SEQUENCE),
        payment_date=body.payment_date,
        amount=body.amount,
        currency=currency,
        exchange_rate=rate,
        base_amount=base_amount,
        payment_account_id=source.id,
        reference=body.reference or None,
        notes=body.notes or None,
        idempotency_key=idempotency_key,
        idempotency_hash=idempotency_hash,
        created_by_id=actor.user_id,
        allocations=[
            BillAllocation(
                bill_id=bill_id,
                amount=amount,
                base_amount=parts[bill_id][0],
                payment_base_amount=parts[bill_id][1],
                allocated_on=body.payment_date,
            )
            for bill_id, amount in wanted.items()
        ],
    )
    session.add(payment)
    session.flush()
    label = payment_label(payment)

    # The bank or cash account gives the whole amount on one side, payables take it on the other.
    entry = JournalEntry(
        entry_date=payment.payment_date,
        description=f"Payment {label} to {vendor.name}"[:500],
        reference=payment.reference,
        source_type=SOURCE_TYPE,
        source_id=payment.id,
        created_by_id=actor.user_id,
        currency=currency,
        exchange_rate=rate,
        lines=_entry_lines(source.id, payment.amount, base_amount, control_amounts, rate),
    )
    session.add(entry)
    session.flush()
    journals.post_entry(session, actor, entry)
    payment.journal_entry_id = entry.id
    session.flush()
    for bill_id, (settled, given) in parts.items():
        _post_difference(
            session, actor, payment, bills[bill_id], SIGN * (given - settled), body.payment_date
        )
    audit(
        session,
        actor,
        "vendor_payment.recorded",
        "vendor_payment",
        payment.id,
        {
            "number": label,
            "vendor": vendor.name,
            "payment_date": str(payment.payment_date),
            "amount": f"{payment.amount:.4f}",
            "bills": [bill_label(bills[bill_id]) for bill_id in wanted],
        },
    )
    return payment


def _entry_lines(
    money_account_id: int,
    amount: Decimal,
    base_amount: Decimal,
    control_amounts: dict[int, tuple[Decimal, Decimal]],
    rate: Decimal | None,
) -> list[JournalLine]:
    """Money paid: debit accounts payable, credit the bank.

    In a foreign currency each line also keeps the amount in that currency.
    """
    foreign = rate is not None
    money = JournalLine(
        account_id=money_account_id,
        **{MONEY_SIDE: base_amount, f"foreign_{MONEY_SIDE}": amount if foreign else ZERO},
    )
    control = [
        JournalLine(
            account_id=account_id,
            **{CONTROL_SIDE: base, f"foreign_{CONTROL_SIDE}": part if foreign else ZERO},
        )
        for account_id, (part, base) in control_amounts.items()
    ]
    # Debits first, as an entry is usually written.
    lines = [money, *control] if MONEY_SIDE == "debit" else [*control, money]
    for number, line in enumerate(lines, start=1):
        line.line_no = number
    return lines


def _post_difference(
    session: Session,
    actor: Actor,
    payment: VendorPayment,
    bill: Bill,
    control_debit: Decimal,
    on: date,
) -> None:
    """Posts the exchange gain or loss between a payment and a bill it settles."""
    if control_debit and bill.payable_account_id is not None:
        exchange.post_difference(
            session,
            actor,
            on=on,
            control_account_id=bill.payable_account_id,
            control_debit=control_debit,
            description=f"Exchange difference: payment {payment_label(payment)} and bill "
            f"{bill_label(bill)}",
            source_type=SOURCE_TYPE,
            source_id=payment.id,
        )


def _require_posted(payment: VendorPayment) -> None:
    if payment.status is not PaymentStatus.POSTED:
        raise HTTPException(status.HTTP_409_CONFLICT, "This payment is void")


def apply_payment(
    session: Session, actor: Actor, payment: VendorPayment, wanted: dict[int, Decimal], on: date
) -> None:
    """Puts money left on a payment against the vendor's bills.

    The payment already reduced accounts payable, so nothing is posted, unless it is
    in a foreign currency and the bill was booked at another rate: the difference is
    then an exchange gain or loss.
    """
    _require_posted(payment)
    vendor = get_vendor(session, payment.vendor_id)
    left = payment.amount - _allocated(payment)
    bills = check_allocations(session, vendor, wanted, left, payment.currency)
    left_base = payment.base_amount - sum(
        (allocation.payment_base_amount for allocation in payment.allocations), ZERO
    )
    places = tenant_money_places(session, actor.tenant_id)
    applied_on = max(on, payment.payment_date)
    existing = {allocation.bill_id: allocation for allocation in payment.allocations}
    differences: list[tuple[Bill, Decimal]] = []
    for bill_id, amount in wanted.items():
        settled = settle_base(session, bills[bill_id], amount, places)
        given = exchange.share(amount, left, left_base, payment.exchange_rate, places)
        left, left_base = left - amount, left_base - given
        differences.append((bills[bill_id], given - settled))
        if bill_id in existing:
            existing[bill_id].amount += amount
            existing[bill_id].base_amount += settled
            existing[bill_id].payment_base_amount += given
        else:
            payment.allocations.append(
                BillAllocation(
                    bill_id=bill_id,
                    amount=amount,
                    base_amount=settled,
                    payment_base_amount=given,
                    allocated_on=applied_on,
                )
            )
    session.flush()
    for bill, difference in differences:
        _post_difference(session, actor, payment, bill, SIGN * difference, applied_on)
    audit(
        session,
        actor,
        "vendor_payment.applied",
        "vendor_payment",
        payment.id,
        {
            "number": payment_label(payment),
            "bills": {bill_label(bills[i]): f"{a:.4f}" for i, a in wanted.items()},
        },
    )


def unapply_payment(session: Session, actor: Actor, payment: VendorPayment, bill_id: int) -> None:
    """Takes a payment off one bill. The money stays with the vendor as credit."""
    _require_posted(payment)
    allocation = next((a for a in payment.allocations if a.bill_id == bill_id), None)
    if allocation is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This payment is not against that bill")
    audit(
        session,
        actor,
        "vendor_payment.unapplied",
        "vendor_payment",
        payment.id,
        {
            "number": payment_label(payment),
            "bill_id": bill_id,
            "amount": f"{allocation.amount:.4f}",
        },
    )
    difference = allocation.payment_base_amount - allocation.base_amount
    payment.allocations.remove(allocation)
    session.flush()
    if difference:
        bill = session.scalars(select(Bill).where(Bill.id == bill_id)).one()
        _post_difference(session, actor, payment, bill, -SIGN * difference, utcnow_seconds().date())


def void_payment(session: Session, actor: Actor, payment: VendorPayment, on: date) -> VendorPayment:
    """Cancels a payment by reversing its journal entry. Its bills are owed again."""
    if payment.status is not PaymentStatus.POSTED or payment.journal_entry_id is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This payment is already void")
    label = payment_label(payment)
    # Exchange differences posted for the bills it settled are taken back with it.
    bill_ids = [allocation.bill_id for allocation in payment.allocations]
    settled = {bill.id: bill for bill in session.scalars(select(Bill).where(Bill.id.in_(bill_ids)))}
    for allocation in payment.allocations:
        difference = allocation.payment_base_amount - allocation.base_amount
        _post_difference(
            session, actor, payment, settled[allocation.bill_id], -SIGN * difference, on
        )
    entry = journals.get_entry(session, payment.journal_entry_id, lock=True)
    journals.reverse_entry(session, actor, entry, on, f"Void of payment {label}", document=True)
    payment.status = PaymentStatus.VOID
    payment.voided_at = utcnow_seconds()
    session.flush()
    audit(
        session,
        actor,
        "vendor_payment.voided",
        "vendor_payment",
        payment.id,
        {"number": label, "amount": f"{payment.amount:.4f}", "entry_date": str(on)},
    )
    return payment


# --- Reading -------------------------------------------------------------------------


def _summary_fields(payment: VendorPayment, vendor_name: str, allocated: Decimal) -> dict:  # type: ignore[type-arg]
    return {
        "id": payment.id,
        "number": payment.number,
        "status": payment.status,
        "vendor_id": payment.vendor_id,
        "vendor_name": vendor_name,
        "payment_date": payment.payment_date,
        "amount": payment.amount,
        "currency": payment.currency,
        "exchange_rate": payment.exchange_rate,
        "unallocated": payment.amount - allocated
        if payment.status is PaymentStatus.POSTED
        else ZERO,
        "reference": payment.reference,
    }


def to_payment_out(session: Session, payment: VendorPayment) -> PaymentOut:
    vendor = get_vendor(session, payment.vendor_id)
    source = session.scalars(select(Account).where(Account.id == payment.payment_account_id)).one()
    bill_ids = [allocation.bill_id for allocation in payment.allocations]
    numbers = dict(session.execute(select(Bill.id, Bill.number).where(Bill.id.in_(bill_ids))).all())
    return PaymentOut(
        **_summary_fields(payment, vendor.name, _allocated(payment)),
        payment_account_id=source.id,
        payment_account_name=f"{source.code} {source.name}",
        notes=payment.notes,
        journal_entry_id=payment.journal_entry_id,
        created_at=payment.created_at,
        voided_at=payment.voided_at,
        allocations=[
            AllocationOut(
                bill_id=allocation.bill_id,
                bill_number=numbers.get(allocation.bill_id),
                amount=allocation.amount,
            )
            for allocation in payment.allocations
        ],
    )


def list_payments(
    session: Session, *, vendor_id: int | None, limit: int, offset: int
) -> tuple[list[PaymentSummaryOut], int]:
    """Payments newest first, with the number of payments that match in total."""
    filters = [] if vendor_id is None else [VendorPayment.vendor_id == vendor_id]
    total = session.scalar(select(func.count(VendorPayment.id)).where(*filters)) or 0
    payments = session.scalars(
        select(VendorPayment)
        .where(*filters)
        .order_by(VendorPayment.payment_date.desc(), VendorPayment.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    vendor_ids = {payment.vendor_id for payment in payments}
    names: dict[int, str] = {}
    allocated: dict[int, Decimal] = {}
    if payments:
        names = dict(
            session.execute(select(Vendor.id, Vendor.name).where(Vendor.id.in_(vendor_ids))).all()
        )
        allocated = dict(
            session.execute(
                select(BillAllocation.payment_id, func.sum(BillAllocation.amount))
                .where(BillAllocation.payment_id.in_([payment.id for payment in payments]))
                .group_by(BillAllocation.payment_id)
            ).all()
        )
    items = [
        PaymentSummaryOut(
            **_summary_fields(payment, names[payment.vendor_id], allocated.get(payment.id, ZERO))
        )
        for payment in payments
    ]
    return items, total
