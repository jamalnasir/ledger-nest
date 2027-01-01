"""Payments received from customers."""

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
from app.sales.customers import get_customer
from app.sales.invoices import invoice_label, paid_amounts
from app.sales.models import (
    Customer,
    CustomerPayment,
    Invoice,
    InvoiceStatus,
    PaymentAllocation,
    PaymentStatus,
)
from app.sales.schemas import AllocationOut, PaymentIn, PaymentOut, PaymentSummaryOut

PAYMENT_SEQUENCE = "customer_payment"
SOURCE_TYPE = "customer_payment"


def payment_label(payment: CustomerPayment) -> str:
    return document_label("PAY", payment.number)


def request_hash(body: PaymentIn) -> str:
    return hashlib.sha256(body.model_dump_json().encode()).hexdigest()


def get_payment(session: Session, payment_id: int, *, lock: bool = False) -> CustomerPayment:
    statement = select(CustomerPayment).where(CustomerPayment.id == payment_id)
    if lock:
        statement = statement.with_for_update()
    payment = session.scalar(statement)
    if payment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Payment not found")
    return payment


def find_by_idempotency_key(session: Session, key: str) -> CustomerPayment | None:
    return session.scalar(select(CustomerPayment).where(CustomerPayment.idempotency_key == key))


def record_payment(
    session: Session,
    actor: Actor,
    body: PaymentIn,
    *,
    idempotency_key: str | None = None,
    idempotency_hash: str | None = None,
) -> CustomerPayment:
    """Records a payment against a customer's invoices and posts it to the ledger.

    The entry debits the account the money went into and credits accounts receivable.
    """
    customer = get_customer(session, body.customer_id)
    deposit = session.scalar(select(Account).where(Account.id == body.deposit_account_id))
    if deposit is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Deposit account not found")
    if deposit.type is not AccountType.ASSET:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Money received goes into an asset account, such as a bank account",
        )

    # Lock the invoices, so two payments at once cannot both pay the same balance.
    wanted = {allocation.invoice_id: allocation.amount for allocation in body.allocations}
    invoices = {
        invoice.id: invoice
        for invoice in session.scalars(
            select(Invoice).where(Invoice.id.in_(wanted)).order_by(Invoice.id).with_for_update()
        )
    }
    paid = paid_amounts(session, wanted)
    receivable_credits: dict[int, Decimal] = {}
    for invoice_id, amount in wanted.items():
        invoice = invoices.get(invoice_id)
        if invoice is None or invoice.customer_id != customer.id:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"One of the invoices does not belong to {customer.name}",
            )
        label = invoice_label(invoice)
        if invoice.status is not InvoiceStatus.POSTED or invoice.receivable_account_id is None:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"Invoice {label} is {invoice.status.value}, so it cannot be paid",
            )
        owed = invoice.total - paid.get(invoice_id, Decimal(0))
        if amount > owed:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"Invoice {label} has only {owed:.2f} left to pay",
            )
        account_id = invoice.receivable_account_id
        receivable_credits[account_id] = receivable_credits.get(account_id, Decimal(0)) + amount
    if deposit.id in receivable_credits:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "The money cannot go into the accounts receivable account",
        )

    payment = CustomerPayment(
        customer_id=customer.id,
        number=journals.next_number(session, PAYMENT_SEQUENCE),
        payment_date=body.payment_date,
        amount=body.amount,
        deposit_account_id=deposit.id,
        reference=body.reference or None,
        notes=body.notes or None,
        idempotency_key=idempotency_key,
        idempotency_hash=idempotency_hash,
        created_by_id=actor.user_id,
        allocations=[
            PaymentAllocation(invoice_id=invoice_id, amount=amount)
            for invoice_id, amount in wanted.items()
        ],
    )
    session.add(payment)
    session.flush()
    label = payment_label(payment)

    entry = JournalEntry(
        entry_date=payment.payment_date,
        description=f"Payment {label} from {customer.name}"[:500],
        reference=payment.reference,
        source_type=SOURCE_TYPE,
        source_id=payment.id,
        created_by_id=actor.user_id,
        lines=[
            JournalLine(line_no=1, account_id=deposit.id, debit=payment.amount),
            *(
                JournalLine(line_no=number, account_id=account_id, credit=amount)
                for number, (account_id, amount) in enumerate(receivable_credits.items(), start=2)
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
        "customer_payment.recorded",
        "customer_payment",
        payment.id,
        {
            "number": label,
            "customer": customer.name,
            "payment_date": str(payment.payment_date),
            "amount": f"{payment.amount:.4f}",
            "invoices": [invoice_label(invoices[invoice_id]) for invoice_id in wanted],
        },
    )
    return payment


def void_payment(
    session: Session, actor: Actor, payment: CustomerPayment, on: date
) -> CustomerPayment:
    """Cancels a payment by reversing its journal entry. Its invoices are owed again."""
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
        "customer_payment.voided",
        "customer_payment",
        payment.id,
        {"number": label, "amount": f"{payment.amount:.4f}", "entry_date": str(on)},
    )
    return payment


# --- Reading -------------------------------------------------------------------------


def _summary_fields(payment: CustomerPayment, customer_name: str) -> dict:  # type: ignore[type-arg]
    return {
        "id": payment.id,
        "number": payment.number,
        "status": payment.status,
        "customer_id": payment.customer_id,
        "customer_name": customer_name,
        "payment_date": payment.payment_date,
        "amount": payment.amount,
        "reference": payment.reference,
    }


def to_payment_out(session: Session, payment: CustomerPayment) -> PaymentOut:
    customer = get_customer(session, payment.customer_id)
    deposit = session.scalars(select(Account).where(Account.id == payment.deposit_account_id)).one()
    invoice_ids = [allocation.invoice_id for allocation in payment.allocations]
    numbers = dict(
        session.execute(select(Invoice.id, Invoice.number).where(Invoice.id.in_(invoice_ids))).all()
    )
    return PaymentOut(
        **_summary_fields(payment, customer.name),
        deposit_account_id=deposit.id,
        deposit_account_name=f"{deposit.code} {deposit.name}",
        notes=payment.notes,
        journal_entry_id=payment.journal_entry_id,
        created_at=payment.created_at,
        voided_at=payment.voided_at,
        allocations=[
            AllocationOut(
                invoice_id=allocation.invoice_id,
                invoice_number=numbers.get(allocation.invoice_id),
                amount=allocation.amount,
            )
            for allocation in payment.allocations
        ],
    )


def list_payments(
    session: Session, *, customer_id: int | None, limit: int, offset: int
) -> tuple[list[PaymentSummaryOut], int]:
    """Payments newest first, with the number of payments that match in total."""
    filters = [] if customer_id is None else [CustomerPayment.customer_id == customer_id]
    total = session.scalar(select(func.count(CustomerPayment.id)).where(*filters)) or 0
    payments = session.scalars(
        select(CustomerPayment)
        .where(*filters)
        .order_by(CustomerPayment.payment_date.desc(), CustomerPayment.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    customer_ids = {payment.customer_id for payment in payments}
    names: dict[int, str] = {}
    if customer_ids:
        names = dict(
            session.execute(
                select(Customer.id, Customer.name).where(Customer.id.in_(customer_ids))
            ).all()
        )
    items = [
        PaymentSummaryOut(**_summary_fields(payment, names[payment.customer_id]))
        for payment in payments
    ]
    return items, total
