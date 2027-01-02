"""Purchase orders: what was ordered from a vendor, before the bill arrives."""

from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import utcnow_seconds
from app.ledger import journals, numbering
from app.ledger.common import Actor, audit
from app.ledger.documents import tenant_money_places
from app.purchases import bills
from app.purchases.models import (
    Bill,
    BillStatus,
    OrderStatus,
    PurchaseOrder,
    PurchaseOrderLine,
    Vendor,
)
from app.purchases.order_schemas import OrderIn, OrderOut, OrderSummaryOut
from app.purchases.schemas import BillIn, BillLineIn, BillLineOut
from app.purchases.vendors import get_vendor

ORDER_SEQUENCE = "purchase_order"
ZERO = Decimal(0)


def order_label(order: PurchaseOrder) -> str:
    return numbering.label(ORDER_SEQUENCE, order.number, order)


def get_order(session: Session, order_id: int, *, lock: bool = False) -> PurchaseOrder:
    statement = select(PurchaseOrder).where(PurchaseOrder.id == order_id)
    if lock:
        statement = statement.with_for_update()
    order = session.scalar(statement)
    if order is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Purchase order not found")
    return order


def _live_bills(session: Session, orders: list[PurchaseOrder]) -> set[int]:
    """The bills made from these orders that still exist and are not void."""
    bill_ids = [order.bill_id for order in orders if order.bill_id is not None]
    if not bill_ids:
        return set()
    return set(
        session.scalars(
            select(Bill.id).where(Bill.id.in_(bill_ids), Bill.status != BillStatus.VOID)
        )
    )


def _apply(
    session: Session, actor: Actor, order: PurchaseOrder, body: OrderIn, *, new: bool
) -> None:
    vendor = get_vendor(session, body.vendor_id)
    if not vendor.is_active and (new or order.vendor_id != vendor.id):
        raise HTTPException(status.HTTP_409_CONFLICT, f"{vendor.name} is inactive")
    places = tenant_money_places(session, actor.tenant_id)
    # The same checks and amounts as on a bill, so the order turns into one unchanged.
    priced = bills._build_lines(  # noqa: SLF001
        session, body.lines, places, inclusive=body.prices_include_tax
    )
    lines = [
        PurchaseOrderLine(
            line_no=line.line_no,
            description=line.description,
            quantity=line.quantity,
            unit_price=line.unit_price,
            account_id=line.account_id,
            tax_rate_id=line.tax_rate_id,
            item_id=line.item_id,
            tax_percent=line.tax_percent,
            amount=line.amount,
            tax_amount=line.tax_amount,
        )
        for line in priced
    ]
    order.vendor_id = vendor.id
    order.order_date = body.order_date
    order.expected_date = body.expected_date
    order.reference = body.reference or None
    order.notes = body.notes or None
    order.prices_include_tax = body.prices_include_tax
    if new:
        session.add(order)
    else:
        order.lines.clear()
        session.flush()
    order.lines.extend(lines)
    order.subtotal = sum((line.amount for line in lines), ZERO)
    order.tax_total = sum((line.tax_amount for line in lines), ZERO)
    order.total = order.subtotal + order.tax_total
    session.flush()


def create_draft(session: Session, actor: Actor, body: OrderIn) -> PurchaseOrder:
    order = PurchaseOrder(created_by_id=actor.user_id)
    _apply(session, actor, order, body, new=True)
    return order


def _require_draft(order: PurchaseOrder) -> None:
    if order.status is not OrderStatus.DRAFT:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Only a draft order can be changed or deleted"
        )


def update_draft(
    session: Session, actor: Actor, order: PurchaseOrder, body: OrderIn
) -> PurchaseOrder:
    _require_draft(order)
    _apply(session, actor, order, body, new=False)
    return order


def delete_draft(session: Session, order: PurchaseOrder) -> None:
    _require_draft(order)
    session.delete(order)


def approve(session: Session, actor: Actor, order: PurchaseOrder) -> PurchaseOrder:
    """Gives a draft the next order number. After that it cannot be changed."""
    if order.status is not OrderStatus.DRAFT:
        raise HTTPException(status.HTTP_409_CONFLICT, "This order is not a draft")
    order.number = journals.next_number(session, ORDER_SEQUENCE)
    order.status = OrderStatus.APPROVED
    order.approved_at = utcnow_seconds()
    session.flush()
    audit(
        session,
        actor,
        "purchase_order.approved",
        "purchase_order",
        order.id,
        {"number": order_label(order), "total": f"{order.total:.4f}"},
    )
    return order


def cancel(session: Session, actor: Actor, order: PurchaseOrder) -> PurchaseOrder:
    """Cancels an approved order that has no bill. A draft is deleted instead."""
    if order.status is not OrderStatus.APPROVED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only an approved order can be cancelled")
    if _live_bills(session, [order]):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "A bill was made from this order. Delete or void the bill first.",
        )
    order.status = OrderStatus.CANCELLED
    session.flush()
    audit(
        session,
        actor,
        "purchase_order.cancelled",
        "purchase_order",
        order.id,
        {"number": order_label(order)},
    )
    return order


def convert_to_bill(session: Session, actor: Actor, order: PurchaseOrder) -> Bill:
    """Makes a draft bill with the order's lines, to check against the vendor's invoice."""
    if order.status is not OrderStatus.APPROVED:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Only an approved order can be turned into a bill"
        )
    if _live_bills(session, [order]):
        raise HTTPException(status.HTTP_409_CONFLICT, "A bill was already made from this order")
    today = utcnow_seconds().date()
    bill = bills.create_draft(
        session,
        actor,
        BillIn(
            vendor_id=order.vendor_id,
            bill_date=max(today, order.order_date),
            notes=f"From purchase order {order_label(order)}",
            prices_include_tax=order.prices_include_tax,
            lines=[
                BillLineIn(
                    description=line.description,
                    quantity=line.quantity,
                    unit_price=line.unit_price,
                    account_id=line.account_id,
                    tax_rate_id=line.tax_rate_id,
                    item_id=line.item_id,
                )
                for line in order.lines
            ],
        ),
    )
    order.bill_id = bill.id
    session.flush()
    audit(
        session,
        actor,
        "purchase_order.billed",
        "purchase_order",
        order.id,
        {"number": order_label(order), "bill_id": bill.id},
    )
    return bill


# --- Reading -------------------------------------------------------------------------


def _summary_fields(order: PurchaseOrder, vendor_name: str, billed: bool) -> dict[str, object]:
    return {
        "id": order.id,
        "number": order.number,
        "status": "billed" if billed else order.status.value,
        "vendor_id": order.vendor_id,
        "vendor_name": vendor_name,
        "order_date": order.order_date,
        "expected_date": order.expected_date,
        "reference": order.reference,
        "subtotal": order.subtotal,
        "tax_total": order.tax_total,
        "prices_include_tax": order.prices_include_tax,
        "total": order.total,
        "bill_id": order.bill_id if billed else None,
    }


def to_order_out(session: Session, order: PurchaseOrder) -> OrderOut:
    vendor = get_vendor(session, order.vendor_id)
    billed = order.bill_id in _live_bills(session, [order])
    return OrderOut(
        **_summary_fields(order, vendor.name, billed),
        notes=order.notes,
        created_at=order.created_at,
        approved_at=order.approved_at,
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
                tax_percent=line.tax_percent,
                amount=line.amount,
                tax_amount=line.tax_amount,
            )
            for line in order.lines
        ],
    )


def list_orders(
    session: Session, *, vendor_id: int | None, limit: int, offset: int
) -> tuple[list[OrderSummaryOut], int]:
    """Orders newest first, with the number of orders that match in total."""
    filters = [] if vendor_id is None else [PurchaseOrder.vendor_id == vendor_id]
    total = session.scalar(select(func.count(PurchaseOrder.id)).where(*filters)) or 0
    orders = list(
        session.scalars(
            select(PurchaseOrder)
            .where(*filters)
            .order_by(PurchaseOrder.order_date.desc(), PurchaseOrder.id.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    names: dict[int, str] = {}
    if orders:
        names = dict(
            session.execute(
                select(Vendor.id, Vendor.name).where(
                    Vendor.id.in_({order.vendor_id for order in orders})
                )
            ).all()
        )
    live = _live_bills(session, orders)
    items = [
        OrderSummaryOut(**_summary_fields(order, names[order.vendor_id], order.bill_id in live))
        for order in orders
    ]
    return items, total
