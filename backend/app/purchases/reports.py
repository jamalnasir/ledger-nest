"""Purchases reports."""

from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.purchases.bills import credited_amounts, paid_amounts
from app.purchases.models import (
    Bill,
    BillAllocation,
    BillKind,
    BillStatus,
    PaymentStatus,
    Vendor,
    VendorPayment,
)
from app.purchases.schemas import AgedPayablesOut, AgedRowOut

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
    """Credit with each vendor on `as_of`: vendor credits and payments not put against bills."""
    credit: dict[int, Decimal] = {}

    def add(vendor_id: int, amount: Decimal) -> None:
        credit[vendor_id] = credit.get(vendor_id, ZERO) + amount

    applied = credited_amounts(session, as_of=as_of, by_vendor_credit=True, base=True)
    vendor_credits = session.execute(
        select(Bill.id, Bill.vendor_id, Bill.base_total).where(
            Bill.kind == BillKind.VENDOR_CREDIT,
            Bill.status == BillStatus.POSTED,
            Bill.bill_date <= as_of,
        )
    )
    for vendor_credit_id, vendor_id, total in vendor_credits:
        add(vendor_id, total - applied.get(vendor_credit_id, ZERO))

    allocated = dict(
        session.execute(
            select(BillAllocation.payment_id, func.sum(BillAllocation.payment_base_amount))
            .where(BillAllocation.allocated_on <= as_of)
            .group_by(BillAllocation.payment_id)
        ).all()
    )
    payments = session.execute(
        select(VendorPayment.id, VendorPayment.vendor_id, VendorPayment.base_amount).where(
            VendorPayment.status == PaymentStatus.POSTED, VendorPayment.payment_date <= as_of
        )
    )
    for payment_id, vendor_id, amount in payments:
        add(vendor_id, amount - allocated.get(payment_id, ZERO))
    return {vendor_id: amount for vendor_id, amount in credit.items() if amount}


def aged_payables(session: Session, as_of: date) -> AgedPayablesOut:
    """What is owed to each vendor on `as_of`, split by how long it has been overdue.

    Counts posted bills dated on or before `as_of`, less what was paid or credited
    against them by then. Credit not yet put against a bill is shown in its own
    column and taken off the total. Voided documents are left out whatever the date, so
    a later void changes the report for earlier dates too.
    """
    bills = session.execute(
        select(Bill.id, Bill.vendor_id, Bill.due_date, Bill.base_total).where(
            Bill.kind == BillKind.BILL,
            Bill.status == BillStatus.POSTED,
            Bill.bill_date <= as_of,
        )
    ).all()
    # In the company's currency, so documents in several currencies add up.
    paid = paid_amounts(session, as_of=as_of, base=True)
    credited = credited_amounts(session, as_of=as_of, base=True)

    by_vendor: dict[int, dict[str, Decimal]] = {}
    for bill in bills:
        owed = bill.base_total - paid.get(bill.id, ZERO) - credited.get(bill.id, ZERO)
        if owed <= 0:
            continue
        amounts = by_vendor.setdefault(bill.vendor_id, dict.fromkeys(BUCKETS, ZERO))
        amounts[_bucket((as_of - bill.due_date).days)] += owed
    credit = unapplied_credit(session, as_of)
    for vendor_id in credit:
        by_vendor.setdefault(vendor_id, dict.fromkeys(BUCKETS, ZERO))

    names: dict[int, str] = {}
    if by_vendor:
        names = dict(
            session.execute(select(Vendor.id, Vendor.name).where(Vendor.id.in_(by_vendor))).all()
        )
    rows = sorted(
        (
            AgedRowOut(
                vendor_id=vendor_id,
                vendor_name=names[vendor_id],
                **amounts,
                credit=credit.get(vendor_id, ZERO),
                total=sum(amounts.values(), ZERO) - credit.get(vendor_id, ZERO),
            )
            for vendor_id, amounts in by_vendor.items()
        ),
        key=lambda row: row.vendor_name.lower(),
    )
    totals = {bucket: sum((getattr(r, bucket) for r in rows), ZERO) for bucket in BUCKETS}
    total_credit = sum(credit.values(), ZERO)
    return AgedPayablesOut(
        as_of=as_of,
        rows=rows,
        totals=AgedRowOut(
            vendor_id=0,
            vendor_name="Total",
            **totals,
            credit=total_credit,
            total=sum(totals.values(), ZERO) - total_credit,
        ),
    )
