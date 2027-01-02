from datetime import date
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.inventory.models import StockLevel, StockMovement
from app.items.models import Item, ItemKind
from app.items.schemas import ItemIn, ItemOut, ItemReportOut, ItemReportRowOut
from app.ledger.common import Actor, audit
from app.ledger.models import Account, AccountType
from app.purchases.models import (
    Bill,
    BillKind,
    BillLine,
    BillStatus,
    PurchaseOrderLine,
)
from app.sales.models import (
    Invoice,
    InvoiceKind,
    InvoiceLine,
    InvoiceStatus,
    QuotationLine,
    TaxRate,
)

ZERO = Decimal(0)


def to_item_out(item: Item, on_hand: Decimal | None = None) -> ItemOut:
    out = ItemOut.model_validate(item, from_attributes=True)
    if item.track_stock:
        out.quantity_on_hand = on_hand or ZERO
    return out


def items_out(session: Session, items: list[Item]) -> list[ItemOut]:
    """The items with what is in stock of each."""
    tracked = [item.id for item in items if item.track_stock]
    rows = (
        session.execute(
            select(StockLevel.item_id, func.sum(StockLevel.quantity))
            .where(StockLevel.item_id.in_(tracked))
            .group_by(StockLevel.item_id)
        ).all()
        if tracked
        else []
    )
    on_hand = {item_id: Decimal(quantity or 0) for item_id, quantity in rows}
    return [to_item_out(item, on_hand.get(item.id)) for item in items]


def _has_moved(session: Session, item_id: int) -> bool:
    found = session.scalar(
        select(StockMovement.id).where(StockMovement.item_id == item_id).limit(1)
    )
    return found is not None


def list_items(session: Session, *, active_only: bool = False) -> list[Item]:
    statement = select(Item).order_by(Item.code)
    if active_only:
        statement = statement.where(Item.is_active)
    return list(session.scalars(statement))


def get_item(session: Session, item_id: int, *, lock: bool = False) -> Item:
    statement = select(Item).where(Item.id == item_id)
    if lock:
        statement = statement.with_for_update()
    item = session.scalar(statement)
    if item is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Item not found")
    return item


def check_items(session: Session, item_ids: set[int | None]) -> None:
    """Refuses a line that names an item this company does not have."""
    wanted = {item_id for item_id in item_ids if item_id is not None}
    if not wanted:
        return
    found = set(session.scalars(select(Item.id).where(Item.id.in_(wanted))))
    if wanted - found:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "A line uses an unknown item")


def _check(session: Session, body: ItemIn, *, except_id: int | None = None) -> None:
    existing = session.scalar(select(Item.id).where(Item.code == body.code))
    if existing is not None and existing != except_id:
        raise HTTPException(status.HTTP_409_CONFLICT, f"The code {body.code} is already in use")
    if body.track_stock and body.kind is not ItemKind.PRODUCT:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Stock can be tracked for products only"
        )

    def account(account_id: int | None, allowed: tuple[AccountType, ...], words: str) -> None:
        if account_id is None:
            return
        found = session.scalar(select(Account).where(Account.id == account_id))
        if found is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Account not found")
        if found.type not in allowed:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"{found.code} {found.name} is not {words}",
            )

    account(body.income_account_id, (AccountType.INCOME,), "an income account")
    account(
        body.expense_account_id,
        (AccountType.EXPENSE, AccountType.ASSET),
        "an expense or asset account",
    )
    rate_ids = {body.sale_tax_rate_id, body.purchase_tax_rate_id} - {None}
    if rate_ids:
        found_rates = set(session.scalars(select(TaxRate.id).where(TaxRate.id.in_(rate_ids))))
        if rate_ids - found_rates:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Tax rate not found")


def _set(item: Item, body: ItemIn) -> None:
    for field, value in body.model_dump().items():
        setattr(item, field, value or None if isinstance(value, str) else value)
    item.code, item.name = body.code, body.name


def create_item(session: Session, actor: Actor, body: ItemIn) -> Item:
    _check(session, body)
    item = Item()
    _set(item, body)
    session.add(item)
    session.flush()
    audit(session, actor, "item.created", "item", item.id, {"code": item.code, "name": item.name})
    return item


def update_item(session: Session, actor: Actor, item: Item, body: ItemIn) -> Item:
    """Changes an item. Documents keep what their lines were saved with."""
    _check(session, body, except_id=item.id)
    if item.track_stock and not body.track_stock and _has_moved(session, item.id):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This item has stock movements, so its stock must stay tracked",
        )
    _set(item, body)
    session.flush()
    audit(session, actor, "item.updated", "item", item.id, {"code": item.code, "name": item.name})
    return item


def delete_item(session: Session, actor: Actor, item: Item) -> None:
    for column in (
        StockMovement.item_id,
        InvoiceLine.item_id,
        BillLine.item_id,
        PurchaseOrderLine.item_id,
        QuotationLine.item_id,
    ):
        if session.scalar(select(column).where(column == item.id).limit(1)) is not None:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "This item is used on documents. Make it inactive instead of deleting it.",
            )
    audit(session, actor, "item.deleted", "item", item.id, {"code": item.code, "name": item.name})
    session.delete(item)


def item_report(session: Session, date_from: date, date_to: date) -> ItemReportOut:
    """What was sold and bought of each item between two dates, from posted documents."""
    sale_sign = case((Invoice.kind == InvoiceKind.CREDIT_NOTE, -1), else_=1)
    sold = session.execute(
        select(
            InvoiceLine.item_id,
            func.sum(InvoiceLine.quantity * sale_sign),
            func.sum(InvoiceLine.amount * sale_sign * func.coalesce(Invoice.exchange_rate, 1)),
        )
        .join(Invoice, Invoice.id == InvoiceLine.invoice_id)
        .where(
            Invoice.status == InvoiceStatus.POSTED,
            Invoice.invoice_date >= date_from,
            Invoice.invoice_date <= date_to,
        )
        .group_by(InvoiceLine.item_id)
    ).all()
    purchase_sign = case((Bill.kind == BillKind.VENDOR_CREDIT, -1), else_=1)
    bought = session.execute(
        select(
            BillLine.item_id,
            func.sum(BillLine.quantity * purchase_sign),
            func.sum(BillLine.amount * purchase_sign * func.coalesce(Bill.exchange_rate, 1)),
        )
        .join(Bill, Bill.id == BillLine.bill_id)
        .where(
            Bill.status == BillStatus.POSTED,
            Bill.bill_date >= date_from,
            Bill.bill_date <= date_to,
        )
        .group_by(BillLine.item_id)
    ).all()

    figures: dict[int | None, list[Decimal]] = {}
    for item_id, quantity, amount in sold:
        row = figures.setdefault(item_id, [ZERO, ZERO, ZERO, ZERO])
        row[0], row[1] = Decimal(quantity or 0), Decimal(amount or 0)
    for item_id, quantity, amount in bought:
        row = figures.setdefault(item_id, [ZERO, ZERO, ZERO, ZERO])
        row[2], row[3] = Decimal(quantity or 0), Decimal(amount or 0)

    items = {item.id: item for item in list_items(session)}
    rows = [
        ItemReportRowOut(
            item_id=item_id,
            code=items[item_id].code if item_id in items else "",
            name=items[item_id].name if item_id in items else "Lines with no item",
            quantity_sold=row[0],
            sales=row[1],
            quantity_bought=row[2],
            purchases=row[3],
        )
        for item_id, row in figures.items()
    ]
    rows.sort(key=lambda row: (row.item_id is None, -row.sales, row.code))
    return ItemReportOut(
        date_from=date_from,
        date_to=date_to,
        rows=rows,
        total_sales=sum((row.sales for row in rows), ZERO),
        total_purchases=sum((row.purchases for row in rows), ZERO),
    )
