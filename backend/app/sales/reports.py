"""Sales reports."""

from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.sales.invoices import paid_amounts
from app.sales.models import Customer, Invoice, InvoiceStatus
from app.sales.schemas import AgedReceivablesOut, AgedRowOut

BUCKETS = ("current", "days_1_30", "days_31_60", "days_61_90", "over_90")


def _bucket(days_overdue: int) -> str:
    if days_overdue <= 0:
        return "current"
    if days_overdue <= 30:
        return "days_1_30"
    if days_overdue <= 60:
        return "days_31_60"
    return "days_61_90" if days_overdue <= 90 else "over_90"


def aged_receivables(session: Session, as_of: date) -> AgedReceivablesOut:
    """What each customer owes on `as_of`, split by how long it has been overdue.

    Counts posted invoices dated on or before `as_of`, less payments dated on or before
    it. Voided invoices and payments are left out whatever the date, so a later void
    changes the report for earlier dates too.
    """
    invoices = session.execute(
        select(Invoice.id, Invoice.customer_id, Invoice.due_date, Invoice.total).where(
            Invoice.status == InvoiceStatus.POSTED, Invoice.invoice_date <= as_of
        )
    ).all()
    paid = paid_amounts(session, as_of=as_of)

    by_customer: dict[int, dict[str, Decimal]] = {}
    for invoice in invoices:
        owed = invoice.total - paid.get(invoice.id, Decimal(0))
        if owed <= 0:
            continue
        amounts = by_customer.setdefault(invoice.customer_id, dict.fromkeys(BUCKETS, Decimal(0)))
        amounts[_bucket((as_of - invoice.due_date).days)] += owed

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
                total=sum(amounts.values(), Decimal(0)),
            )
            for customer_id, amounts in by_customer.items()
        ),
        key=lambda row: row.customer_name.lower(),
    )
    totals = {bucket: sum((getattr(r, bucket) for r in rows), Decimal(0)) for bucket in BUCKETS}
    return AgedReceivablesOut(
        as_of=as_of,
        rows=rows,
        totals=AgedRowOut(
            customer_id=0,
            customer_name="Total",
            **totals,
            total=sum(totals.values(), Decimal(0)),
        ),
    )
