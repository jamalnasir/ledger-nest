"""Payments made to vendors."""

import hashlib
from datetime import date
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import utcnow_seconds
from app.ledger import journals
from app.ledger.common import Actor, audit
from app.ledger.documents import document_label
from app.ledger.models import Account, AccountType, JournalEntry, JournalLine
from app.purchases.bills import bill_label, paid_amounts
from app.purchases.models import (
    Bill,
    BillAllocation,
    BillStatus,
    PaymentStatus,
    Vendor,
    VendorPayment,
)
from app.purchases.schemas import AllocationOut, PaymentIn, PaymentOut, PaymentSummaryOut
from app.purchases.vendors import get_vendor

PAYMENT_SEQUENCE = "vendor_payment"
SOURCE_TYPE = "vendor_payment"


def payment_label(payment: VendorPayment) -> str:
    return document_label("VPAY", payment.number)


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


def record_payment(
    session: Session,
    actor: Actor,
    body: PaymentIn,
    *,
    idempotency_key: str | None = None,
    idempotency_hash: str | None = None,
) -> VendorPayment:
    """Records a payment against a vendor's bills and posts it to the ledger.

    The entry debits accounts payable and credits the account the money came out of.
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

    # Lock the bills, so two payments at once cannot both pay the same balance.
    wanted = {allocation.bill_id: allocation.amount for allocation in body.allocations}
    bills = {
        bill.id: bill
        for bill in session.scalars(
            select(Bill).where(Bill.id.in_(wanted)).order_by(Bill.id).with_for_update()
        )
    }
    paid = paid_amounts(session, wanted)
    payable_debits: dict[int, Decimal] = {}
    for bill_id, amount in wanted.items():
        bill = bills.get(bill_id)
        if bill is None or bill.vendor_id != vendor.id:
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
        owed = bill.total - paid.get(bill_id, Decimal(0))
        if amount > owed:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"Bill {label} has only {owed:.2f} left to pay",
            )
        account_id = bill.payable_account_id
        payable_debits[account_id] = payable_debits.get(account_id, Decimal(0)) + amount
    if source.id in payable_debits:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "The money cannot come out of the accounts payable account",
        )

    payment = VendorPayment(
        vendor_id=vendor.id,
        number=journals.next_number(session, PAYMENT_SEQUENCE),
        payment_date=body.payment_date,
        amount=body.amount,
        payment_account_id=source.id,
        reference=body.reference or None,
        notes=body.notes or None,
        idempotency_key=idempotency_key,
        idempotency_hash=idempotency_hash,
        created_by_id=actor.user_id,
        allocations=[
            BillAllocation(bill_id=bill_id, amount=amount) for bill_id, amount in wanted.items()
        ],
    )
    session.add(payment)
    session.flush()
    label = payment_label(payment)

    entry = JournalEntry(
        entry_date=payment.payment_date,
        description=f"Payment {label} to {vendor.name}"[:500],
        reference=payment.reference,
        source_type=SOURCE_TYPE,
        source_id=payment.id,
        created_by_id=actor.user_id,
        lines=[
            *(
                JournalLine(line_no=number, account_id=account_id, debit=amount)
                for number, (account_id, amount) in enumerate(payable_debits.items(), start=1)
            ),
            JournalLine(
                line_no=len(payable_debits) + 1, account_id=source.id, credit=payment.amount
            ),
        ],
    )
    session.add(entry)
    session.flush()
    journals.post_entry(session, actor, entry)
    payment.journal_entry_id = entry.id
    session.flush()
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


def void_payment(session: Session, actor: Actor, payment: VendorPayment, on: date) -> VendorPayment:
    """Cancels a payment by reversing its journal entry. Its bills are owed again."""
    if payment.status is not PaymentStatus.POSTED or payment.journal_entry_id is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This payment is already void")
    label = payment_label(payment)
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


def _summary_fields(payment: VendorPayment, vendor_name: str) -> dict:  # type: ignore[type-arg]
    return {
        "id": payment.id,
        "number": payment.number,
        "status": payment.status,
        "vendor_id": payment.vendor_id,
        "vendor_name": vendor_name,
        "payment_date": payment.payment_date,
        "amount": payment.amount,
        "reference": payment.reference,
    }


def to_payment_out(session: Session, payment: VendorPayment) -> PaymentOut:
    vendor = get_vendor(session, payment.vendor_id)
    source = session.scalars(select(Account).where(Account.id == payment.payment_account_id)).one()
    bill_ids = [allocation.bill_id for allocation in payment.allocations]
    numbers = dict(session.execute(select(Bill.id, Bill.number).where(Bill.id.in_(bill_ids))).all())
    return PaymentOut(
        **_summary_fields(payment, vendor.name),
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
    if vendor_ids:
        names = dict(
            session.execute(select(Vendor.id, Vendor.name).where(Vendor.id.in_(vendor_ids))).all()
        )
    items = [
        PaymentSummaryOut(**_summary_fields(payment, names[payment.vendor_id]))
        for payment in payments
    ]
    return items, total
