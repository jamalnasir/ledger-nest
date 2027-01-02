"""Payments received from customers."""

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
from app.sales.customers import get_customer
from app.sales.invoices import check_allocations, invoice_label, settle_base
from app.sales.models import (
    Customer,
    CustomerPayment,
    Invoice,
    PaymentAllocation,
    PaymentStatus,
)
from app.sales.schemas import AllocationOut, PaymentIn, PaymentOut, PaymentSummaryOut
from app.sales.settings import receivable_account

PAYMENT_SEQUENCE = "customer_payment"
SOURCE_TYPE = "customer_payment"
ZERO = Decimal(0)
# Money received is a debit to the bank and a credit to receivables. When a payment gives
# more of the company's currency than the invoice was booked at, receivables are debited
# with the difference, and that is a gain.
MONEY_SIDE, CONTROL_SIDE, SIGN = "debit", "credit", 1


def payment_label(payment: CustomerPayment) -> str:
    return numbering.label(PAYMENT_SEQUENCE, payment.number, payment)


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


def _allocated(payment: CustomerPayment) -> Decimal:
    return sum((allocation.amount for allocation in payment.allocations), ZERO)


def record_payment(
    session: Session,
    actor: Actor,
    body: PaymentIn,
    *,
    idempotency_key: str | None = None,
    idempotency_hash: str | None = None,
) -> CustomerPayment:
    """Records a payment from a customer and posts it to the ledger.

    The entry debits the account the money went into and credits accounts receivable.
    The part not put against an invoice stays on the customer's account as credit.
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

    currency, rate = exchange.document_currency(session, body.currency, body.exchange_rate)
    places = tenant_money_places(session, actor.tenant_id)
    wanted = {allocation.invoice_id: allocation.amount for allocation in body.allocations}
    invoices = check_allocations(session, customer, wanted, body.amount, currency)
    base_amount = exchange.to_base(body.amount, rate, places)
    # For each control account: the amount in the payment's currency and in the company's.
    control_amounts: dict[int, tuple[Decimal, Decimal]] = {}

    def add(account_id: int, amount: Decimal, base: Decimal) -> None:
        foreign, so_far = control_amounts.get(account_id, (ZERO, ZERO))
        control_amounts[account_id] = (foreign + amount, so_far + base)

    # For each invoice: what it is relieved of, and what the payment gives, in the
    # company's currency. They differ when the two were booked at different rates.
    parts: dict[int, tuple[Decimal, Decimal]] = {}
    left, left_base = body.amount, base_amount
    for invoice_id, amount in wanted.items():
        given = exchange.share(amount, left, left_base, rate, places)
        left, left_base = left - amount, left_base - given
        parts[invoice_id] = (settle_base(session, invoices[invoice_id], amount, places), given)
        account_id = invoices[invoice_id].receivable_account_id
        if account_id is not None:
            add(account_id, amount, given)
    if left:
        add(receivable_account(session).id, left, left_base)
    if deposit.id in control_amounts:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "The money cannot go into the accounts receivable account",
        )

    payment = CustomerPayment(
        customer_id=customer.id,
        number=journals.next_number(session, PAYMENT_SEQUENCE),
        payment_date=body.payment_date,
        amount=body.amount,
        currency=currency,
        exchange_rate=rate,
        base_amount=base_amount,
        deposit_account_id=deposit.id,
        reference=body.reference or None,
        notes=body.notes or None,
        idempotency_key=idempotency_key,
        idempotency_hash=idempotency_hash,
        created_by_id=actor.user_id,
        allocations=[
            PaymentAllocation(
                invoice_id=invoice_id,
                amount=amount,
                base_amount=parts[invoice_id][0],
                payment_base_amount=parts[invoice_id][1],
                allocated_on=body.payment_date,
            )
            for invoice_id, amount in wanted.items()
        ],
    )
    session.add(payment)
    session.flush()
    label = payment_label(payment)

    # The bank or cash account takes the whole amount on one side, receivables the other.
    entry = JournalEntry(
        entry_date=payment.payment_date,
        description=f"Payment {label} from {customer.name}"[:500],
        reference=payment.reference,
        source_type=SOURCE_TYPE,
        source_id=payment.id,
        created_by_id=actor.user_id,
        currency=currency,
        exchange_rate=rate,
        lines=_entry_lines(deposit.id, payment.amount, base_amount, control_amounts, rate),
    )
    session.add(entry)
    session.flush()
    journals.post_entry(session, actor, entry)
    payment.journal_entry_id = entry.id
    session.flush()
    for invoice_id, (settled, given) in parts.items():
        _post_difference(
            session,
            actor,
            payment,
            invoices[invoice_id],
            SIGN * (given - settled),
            body.payment_date,
        )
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


def _entry_lines(
    money_account_id: int,
    amount: Decimal,
    base_amount: Decimal,
    control_amounts: dict[int, tuple[Decimal, Decimal]],
    rate: Decimal | None,
) -> list[JournalLine]:
    """Money received: debit the bank, credit accounts receivable.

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
    payment: CustomerPayment,
    invoice: Invoice,
    control_debit: Decimal,
    on: date,
) -> None:
    """Posts the exchange gain or loss between a payment and an invoice it settles."""
    if control_debit and invoice.receivable_account_id is not None:
        exchange.post_difference(
            session,
            actor,
            on=on,
            control_account_id=invoice.receivable_account_id,
            control_debit=control_debit,
            description=f"Exchange difference: payment {payment_label(payment)} and invoice "
            f"{invoice_label(invoice)}",
            source_type=SOURCE_TYPE,
            source_id=payment.id,
        )


def _require_posted(payment: CustomerPayment) -> None:
    if payment.status is not PaymentStatus.POSTED:
        raise HTTPException(status.HTTP_409_CONFLICT, "This payment is void")


def apply_payment(
    session: Session, actor: Actor, payment: CustomerPayment, wanted: dict[int, Decimal], on: date
) -> None:
    """Puts money left on a payment against the customer's invoices.

    The payment already reduced accounts receivable, so nothing is posted, unless it is
    in a foreign currency and the invoice was booked at another rate: the difference is
    then an exchange gain or loss.
    """
    _require_posted(payment)
    customer = get_customer(session, payment.customer_id)
    left = payment.amount - _allocated(payment)
    invoices = check_allocations(session, customer, wanted, left, payment.currency)
    left_base = payment.base_amount - sum(
        (allocation.payment_base_amount for allocation in payment.allocations), ZERO
    )
    places = tenant_money_places(session, actor.tenant_id)
    applied_on = max(on, payment.payment_date)
    existing = {allocation.invoice_id: allocation for allocation in payment.allocations}
    differences: list[tuple[Invoice, Decimal]] = []
    for invoice_id, amount in wanted.items():
        settled = settle_base(session, invoices[invoice_id], amount, places)
        given = exchange.share(amount, left, left_base, payment.exchange_rate, places)
        left, left_base = left - amount, left_base - given
        differences.append((invoices[invoice_id], given - settled))
        if invoice_id in existing:
            existing[invoice_id].amount += amount
            existing[invoice_id].base_amount += settled
            existing[invoice_id].payment_base_amount += given
        else:
            payment.allocations.append(
                PaymentAllocation(
                    invoice_id=invoice_id,
                    amount=amount,
                    base_amount=settled,
                    payment_base_amount=given,
                    allocated_on=applied_on,
                )
            )
    session.flush()
    for invoice, difference in differences:
        _post_difference(session, actor, payment, invoice, SIGN * difference, applied_on)
    audit(
        session,
        actor,
        "customer_payment.applied",
        "customer_payment",
        payment.id,
        {
            "number": payment_label(payment),
            "invoices": {invoice_label(invoices[i]): f"{a:.4f}" for i, a in wanted.items()},
        },
    )


def unapply_payment(
    session: Session, actor: Actor, payment: CustomerPayment, invoice_id: int
) -> None:
    """Takes a payment off one invoice. The money stays on the customer's account."""
    _require_posted(payment)
    allocation = next((a for a in payment.allocations if a.invoice_id == invoice_id), None)
    if allocation is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This payment is not against that invoice")
    audit(
        session,
        actor,
        "customer_payment.unapplied",
        "customer_payment",
        payment.id,
        {
            "number": payment_label(payment),
            "invoice_id": invoice_id,
            "amount": f"{allocation.amount:.4f}",
        },
    )
    difference = allocation.payment_base_amount - allocation.base_amount
    payment.allocations.remove(allocation)
    session.flush()
    if difference:
        invoice = session.scalars(select(Invoice).where(Invoice.id == invoice_id)).one()
        _post_difference(
            session, actor, payment, invoice, -SIGN * difference, utcnow_seconds().date()
        )


def void_payment(
    session: Session, actor: Actor, payment: CustomerPayment, on: date
) -> CustomerPayment:
    """Cancels a payment by reversing its journal entry. Its invoices are owed again."""
    if payment.status is not PaymentStatus.POSTED or payment.journal_entry_id is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This payment is already void")
    label = payment_label(payment)
    # Exchange differences posted for the invoices it settled are taken back with it.
    invoice_ids = [allocation.invoice_id for allocation in payment.allocations]
    settled = {
        invoice.id: invoice
        for invoice in session.scalars(select(Invoice).where(Invoice.id.in_(invoice_ids)))
    }
    for allocation in payment.allocations:
        difference = allocation.payment_base_amount - allocation.base_amount
        _post_difference(
            session, actor, payment, settled[allocation.invoice_id], -SIGN * difference, on
        )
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


def _summary_fields(payment: CustomerPayment, customer_name: str, allocated: Decimal) -> dict:  # type: ignore[type-arg]
    return {
        "id": payment.id,
        "number": payment.number,
        "status": payment.status,
        "customer_id": payment.customer_id,
        "customer_name": customer_name,
        "payment_date": payment.payment_date,
        "amount": payment.amount,
        "currency": payment.currency,
        "exchange_rate": payment.exchange_rate,
        "unallocated": payment.amount - allocated
        if payment.status is PaymentStatus.POSTED
        else ZERO,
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
        **_summary_fields(payment, customer.name, _allocated(payment)),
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
    allocated: dict[int, Decimal] = {}
    if payments:
        names = dict(
            session.execute(
                select(Customer.id, Customer.name).where(Customer.id.in_(customer_ids))
            ).all()
        )
        allocated = dict(
            session.execute(
                select(PaymentAllocation.payment_id, func.sum(PaymentAllocation.amount))
                .where(PaymentAllocation.payment_id.in_([payment.id for payment in payments]))
                .group_by(PaymentAllocation.payment_id)
            ).all()
        )
    items = [
        PaymentSummaryOut(
            **_summary_fields(payment, names[payment.customer_id], allocated.get(payment.id, ZERO))
        )
        for payment in payments
    ]
    return items, total
