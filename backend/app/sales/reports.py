"""Sales reports."""

from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.sales.invoices import credited_amounts, paid_amounts
from app.sales.models import (
    Customer,
    CustomerPayment,
    Invoice,
    InvoiceKind,
    InvoiceStatus,
    PaymentAllocation,
    PaymentStatus,
)
from app.sales.schemas import (
    AgedReceivablesOut,
    AgedRowOut,
    CustomerStatementLineOut,
    CustomerStatementOut,
)
from app.tenancy.companies import active_company

BUCKETS = ("current", "days_1_30", "days_31_60", "days_61_90", "over_90")
ZERO = Decimal(0)


def _bucket(days_overdue: int) -> str:
    if days_overdue <= 0:
        return "current"
    if days_overdue <= 30:
        return "days_1_30"
    if days_overdue <= 60:
        return "days_31_60"
    return "days_61_90" if days_overdue <= 90 else "over_90"


def unapplied_credit(session: Session, as_of: date) -> dict[int, Decimal]:
    """Each customer's credit on `as_of`: credit notes and payments not put against invoices."""
    credit: dict[int, Decimal] = {}

    def add(customer_id: int, amount: Decimal) -> None:
        credit[customer_id] = credit.get(customer_id, ZERO) + amount

    applied = credited_amounts(session, as_of=as_of, by_credit_note=True, base=True)
    credit_notes = session.execute(
        select(Invoice.id, Invoice.customer_id, Invoice.base_total).where(
            Invoice.kind == InvoiceKind.CREDIT_NOTE,
            Invoice.status == InvoiceStatus.POSTED,
            Invoice.invoice_date <= as_of,
        )
    )
    for credit_note_id, customer_id, total in credit_notes:
        add(customer_id, total - applied.get(credit_note_id, ZERO))

    allocated = dict(
        session.execute(
            select(PaymentAllocation.payment_id, func.sum(PaymentAllocation.payment_base_amount))
            .where(PaymentAllocation.allocated_on <= as_of)
            .group_by(PaymentAllocation.payment_id)
        ).all()
    )
    payments = session.execute(
        select(CustomerPayment.id, CustomerPayment.customer_id, CustomerPayment.base_amount).where(
            CustomerPayment.status == PaymentStatus.POSTED, CustomerPayment.payment_date <= as_of
        )
    )
    for payment_id, customer_id, amount in payments:
        add(customer_id, amount - allocated.get(payment_id, ZERO))
    return {customer_id: amount for customer_id, amount in credit.items() if amount}


def aged_receivables(session: Session, as_of: date) -> AgedReceivablesOut:
    """What each customer owes on `as_of`, split by how long it has been overdue.

    Counts posted invoices dated on or before `as_of`, less what was paid or credited
    against them by then. Credit not yet put against an invoice is shown in its own
    column and taken off the total. Voided documents are left out whatever the date, so
    a later void changes the report for earlier dates too.
    """
    invoices = session.execute(
        select(Invoice.id, Invoice.customer_id, Invoice.due_date, Invoice.base_total).where(
            Invoice.kind == InvoiceKind.INVOICE,
            Invoice.status == InvoiceStatus.POSTED,
            Invoice.invoice_date <= as_of,
        )
    ).all()
    # In the company's currency, so documents in several currencies add up.
    paid = paid_amounts(session, as_of=as_of, base=True)
    credited = credited_amounts(session, as_of=as_of, base=True)

    by_customer: dict[int, dict[str, Decimal]] = {}
    for invoice in invoices:
        owed = invoice.base_total - paid.get(invoice.id, ZERO) - credited.get(invoice.id, ZERO)
        if owed <= 0:
            continue
        amounts = by_customer.setdefault(invoice.customer_id, dict.fromkeys(BUCKETS, ZERO))
        amounts[_bucket((as_of - invoice.due_date).days)] += owed
    credit = unapplied_credit(session, as_of)
    for customer_id in credit:
        by_customer.setdefault(customer_id, dict.fromkeys(BUCKETS, ZERO))

    names: dict[int, str] = {}
    if by_customer:
        names = dict(
            session.execute(
                select(Customer.id, Customer.name).where(Customer.id.in_(by_customer))
            ).all()
        )
    rows = sorted(
        (
            AgedRowOut(
                customer_id=customer_id,
                customer_name=names[customer_id],
                **amounts,
                credit=credit.get(customer_id, ZERO),
                total=sum(amounts.values(), ZERO) - credit.get(customer_id, ZERO),
            )
            for customer_id, amounts in by_customer.items()
        ),
        key=lambda row: row.customer_name.lower(),
    )
    totals = {bucket: sum((getattr(r, bucket) for r in rows), ZERO) for bucket in BUCKETS}
    total_credit = sum(credit.values(), ZERO)
    return AgedReceivablesOut(
        as_of=as_of,
        rows=rows,
        totals=AgedRowOut(
            customer_id=0,
            customer_name="Total",
            **totals,
            credit=total_credit,
            total=sum(totals.values(), ZERO) - total_credit,
        ),
    )


def customer_statement(
    session: Session,
    customer: Customer,
    date_from: date,
    date_to: date,
    currency: str | None = None,
) -> CustomerStatementOut:
    """A customer's account between two dates: invoices, credit notes and payments.

    The opening balance is what the customer owed the day before `date_from`. Voided
    documents are left out.

    A statement is in one currency: the one asked for, or the company's own, or failing
    that the first the customer has documents in. Amounts in different currencies are
    never added together.
    """
    base = active_company(session).base_currency
    used = {
        code or base
        for code in session.scalars(
            select(Invoice.currency)
            .where(Invoice.customer_id == customer.id, Invoice.status == InvoiceStatus.POSTED)
            .distinct()
        )
    } | {
        code or base
        for code in session.scalars(
            select(CustomerPayment.currency)
            .where(
                CustomerPayment.customer_id == customer.id,
                CustomerPayment.status == PaymentStatus.POSTED,
            )
            .distinct()
        )
    }
    currencies = sorted(used, key=lambda code: (code != base, code))
    chosen = currency or (base if base in used or not used else currencies[0])
    # In the tables the company's own currency is stored as no currency at all.
    stored = None if chosen == base else chosen
    movements: list[tuple[date, int, str, int, int, str | None, Decimal]] = []
    invoices = session.execute(
        select(
            Invoice.invoice_date,
            Invoice.kind,
            Invoice.id,
            Invoice.number,
            Invoice.reference,
            Invoice.total,
        ).where(
            Invoice.customer_id == customer.id,
            Invoice.status == InvoiceStatus.POSTED,
            Invoice.invoice_date <= date_to,
            Invoice.currency.is_(None) if stored is None else Invoice.currency == stored,
        )
    )
    for on, kind, invoice_id, number, reference, total in invoices:
        is_invoice = kind is InvoiceKind.INVOICE
        movements.append(
            (
                on,
                0 if is_invoice else 1,
                kind.value,
                invoice_id,
                number or 0,
                reference,
                total if is_invoice else -total,
            )
        )
    payments = session.execute(
        select(
            CustomerPayment.payment_date,
            CustomerPayment.id,
            CustomerPayment.number,
            CustomerPayment.reference,
            CustomerPayment.amount,
        ).where(
            CustomerPayment.customer_id == customer.id,
            CustomerPayment.status == PaymentStatus.POSTED,
            CustomerPayment.payment_date <= date_to,
            CustomerPayment.currency.is_(None)
            if stored is None
            else CustomerPayment.currency == stored,
        )
    )
    movements += [
        (on, 2, "payment", payment_id, number, reference, -amount)
        for on, payment_id, number, reference, amount in payments
    ]
    movements.sort(key=lambda movement: movement[:4])

    opening = sum((m[6] for m in movements if m[0] < date_from), ZERO)
    balance = opening
    lines = []
    for on, _order, kind_name, document_id, number, reference, amount in movements:
        if on < date_from:
            continue
        balance += amount
        lines.append(
            CustomerStatementLineOut(
                line_date=on,
                kind=kind_name,
                document_id=document_id,
                number=number,
                reference=reference,
                amount=amount,
                balance=balance,
            )
        )
    return CustomerStatementOut(
        customer_id=customer.id,
        customer_name=customer.name,
        currency=chosen,
        currencies=currencies or [base],
        date_from=date_from,
        date_to=date_to,
        opening_balance=opening,
        lines=lines,
        closing_balance=balance,
    )
