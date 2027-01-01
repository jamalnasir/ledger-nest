"""Purchases reports."""

from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.purchases.bills import paid_amounts
from app.purchases.models import Bill, BillStatus, Vendor
from app.purchases.schemas import AgedPayablesOut, AgedRowOut

BUCKETS = ("current", "days_1_30", "days_31_60", "days_61_90", "over_90")


def _bucket(days_overdue: int) -> str:
    if days_overdue <= 0:
        return "current"
    if days_overdue <= 30:
        return "days_1_30"
    if days_overdue <= 60:
        return "days_31_60"
    return "days_61_90" if days_overdue <= 90 else "over_90"


def aged_payables(session: Session, as_of: date) -> AgedPayablesOut:
    """What is owed to each vendor on `as_of`, split by how long it has been overdue.

    Counts posted bills dated on or before `as_of`, less payments dated on or before
    it. Voided bills and payments are left out whatever the date, so a later void
    changes the report for earlier dates too.
    """
    bills = session.execute(
        select(Bill.id, Bill.vendor_id, Bill.due_date, Bill.total).where(
            Bill.status == BillStatus.POSTED, Bill.bill_date <= as_of
        )
    ).all()
    paid = paid_amounts(session, as_of=as_of)

    by_vendor: dict[int, dict[str, Decimal]] = {}
    for bill in bills:
        owed = bill.total - paid.get(bill.id, Decimal(0))
        if owed <= 0:
            continue
        amounts = by_vendor.setdefault(bill.vendor_id, dict.fromkeys(BUCKETS, Decimal(0)))
        amounts[_bucket((as_of - bill.due_date).days)] += owed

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
                total=sum(amounts.values(), Decimal(0)),
            )
            for vendor_id, amounts in by_vendor.items()
        ),
        key=lambda row: row.vendor_name.lower(),
    )
    totals = {bucket: sum((getattr(r, bucket) for r in rows), Decimal(0)) for bucket in BUCKETS}
    return AgedPayablesOut(
        as_of=as_of,
        rows=rows,
        totals=AgedRowOut(
            vendor_id=0,
            vendor_name="Total",
            **totals,
            total=sum(totals.values(), Decimal(0)),
        ),
    )
