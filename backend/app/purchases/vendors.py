"""Vendors."""

from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ledger.common import Actor, audit
from app.purchases.models import (
    Bill,
    BillKind,
    BillStatus,
    PaymentStatus,
    Vendor,
    VendorPayment,
)
from app.purchases.schemas import VendorIn, VendorOut


def get_vendor(session: Session, vendor_id: int, *, lock: bool = False) -> Vendor:
    statement = select(Vendor).where(Vendor.id == vendor_id)
    if lock:
        statement = statement.with_for_update()
    vendor = session.scalar(statement)
    if vendor is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Vendor not found")
    return vendor


def balances(session: Session) -> dict[int, Decimal]:
    """What is owed to each vendor: posted bills, less vendor credits and payments.

    It is negative when there is more credit with the vendor than open bills.
    """
    owed: dict[int, Decimal] = {}
    totals = session.execute(
        select(Bill.vendor_id, Bill.kind, func.sum(Bill.total))
        .where(Bill.status == BillStatus.POSTED)
        .group_by(Bill.vendor_id, Bill.kind)
    )
    for vendor_id, kind, amount in totals:
        sign = 1 if kind is BillKind.BILL else -1
        owed[vendor_id] = owed.get(vendor_id, Decimal(0)) + sign * amount
    paid = session.execute(
        select(VendorPayment.vendor_id, func.sum(VendorPayment.amount))
        .where(VendorPayment.status == PaymentStatus.POSTED)
        .group_by(VendorPayment.vendor_id)
    )
    for vendor_id, amount in paid:
        owed[vendor_id] = owed.get(vendor_id, Decimal(0)) - amount
    return owed


def to_vendor_out(vendor: Vendor, balance: Decimal = Decimal(0)) -> VendorOut:
    return VendorOut(
        id=vendor.id,
        name=vendor.name,
        email=vendor.email,
        phone=vendor.phone,
        address=vendor.address,
        tax_number=vendor.tax_number,
        country=vendor.country,
        payment_terms_days=vendor.payment_terms_days,
        is_active=vendor.is_active,
        balance=balance,
    )


def list_vendors(session: Session) -> list[VendorOut]:
    owed = balances(session)
    vendors = session.scalars(select(Vendor).order_by(Vendor.name))
    return [to_vendor_out(c, owed.get(c.id, Decimal(0))) for c in vendors]


def _check_name_is_free(session: Session, name: str, *, except_id: int | None = None) -> None:
    existing = session.scalar(select(Vendor.id).where(Vendor.name == name))
    if existing is not None and existing != except_id:
        raise HTTPException(status.HTTP_409_CONFLICT, f"There is already a vendor named {name}")


def _apply(vendor: Vendor, body: VendorIn) -> None:
    vendor.name = body.name
    vendor.email = body.email or None
    vendor.phone = body.phone or None
    vendor.address = body.address or None
    vendor.tax_number = body.tax_number or None
    vendor.country = body.country or None
    vendor.payment_terms_days = body.payment_terms_days
    vendor.is_active = body.is_active


def create_vendor(session: Session, actor: Actor, body: VendorIn) -> Vendor:
    _check_name_is_free(session, body.name)
    vendor = Vendor()
    _apply(vendor, body)
    session.add(vendor)
    session.flush()
    audit(session, actor, "vendor.created", "vendor", vendor.id, {"name": vendor.name})
    return vendor


def update_vendor(session: Session, actor: Actor, vendor: Vendor, body: VendorIn) -> Vendor:
    _check_name_is_free(session, body.name, except_id=vendor.id)
    before = {"name": vendor.name, "is_active": vendor.is_active}
    _apply(vendor, body)
    after = {"name": vendor.name, "is_active": vendor.is_active}
    changes = {
        field: {"from": before[field], "to": after[field]}
        for field in before
        if before[field] != after[field]
    }
    audit(session, actor, "vendor.updated", "vendor", vendor.id, changes or None)
    return vendor


def delete_vendor(session: Session, actor: Actor, vendor: Vendor) -> None:
    """Only a vendor with no bills can be deleted; others can be made inactive."""
    used = session.scalar(select(Bill.id).where(Bill.vendor_id == vendor.id).limit(1))
    if used is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This vendor has bills. Make the vendor inactive instead of deleting.",
        )
    audit(session, actor, "vendor.deleted", "vendor", vendor.id, {"name": vendor.name})
    session.delete(vendor)
