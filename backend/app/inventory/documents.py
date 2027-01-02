"""Stock adjustments and transfers between warehouses."""

from datetime import date
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import utcnow_seconds
from app.inventory import stock
from app.inventory.models import (
    StockAdjustment,
    StockAdjustmentLine,
    StockDocumentStatus,
    StockTransfer,
    StockTransferLine,
    Warehouse,
)
from app.inventory.schemas import (
    AdjustmentIn,
    AdjustmentLineOut,
    AdjustmentOut,
    AdjustmentSummaryOut,
    TransferIn,
    TransferLineOut,
    TransferOut,
    TransferSummaryOut,
)
from app.items.models import Item
from app.ledger import journals, numbering
from app.ledger.accounts import has_children
from app.ledger.common import Actor, audit
from app.ledger.documents import round_money, tenant_money_places
from app.ledger.models import Account, JournalEntry, JournalLine

ADJUSTMENT = "stock_adjustment"
TRANSFER = "stock_transfer"
ZERO = Decimal(0)


def adjustment_label(adjustment: StockAdjustment) -> str:
    return numbering.label(ADJUSTMENT, adjustment.number, adjustment)


def transfer_label(transfer: StockTransfer) -> str:
    return numbering.label(TRANSFER, transfer.number, transfer)


def _stock_items(session: Session, item_ids: list[int]) -> dict[int, Item]:
    """Locks the items of a document, and refuses one whose stock is not tracked."""
    items = stock.lock_items(session, item_ids)
    for item_id in item_ids:
        item = items.get(item_id)
        if item is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "A line uses an unknown item"
            )
        if not item.track_stock:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"Stock is not tracked for {item.code} {item.name}",
            )
    return items


def _usable(session: Session, warehouse_id: int) -> Warehouse:
    warehouse = session.scalar(select(Warehouse).where(Warehouse.id == warehouse_id))
    if warehouse is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Warehouse not found")
    if not warehouse.is_active:
        raise HTTPException(status.HTTP_409_CONFLICT, f"The warehouse {warehouse.name} is inactive")
    return warehouse


# --- Adjustments ---------------------------------------------------------------------


def get_adjustment(session: Session, adjustment_id: int, *, lock: bool = False) -> StockAdjustment:
    statement = select(StockAdjustment).where(StockAdjustment.id == adjustment_id)
    if lock:
        statement = statement.with_for_update()
    adjustment = session.scalar(statement)
    if adjustment is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Stock adjustment not found")
    return adjustment


def record_adjustment(session: Session, actor: Actor, body: AdjustmentIn) -> StockAdjustment:
    """Adds stock to a warehouse or takes it away, and posts what that is worth.

    Stock that is added is worth the cost given, or what the item costs now. Stock that
    is taken away leaves at what it cost.
    """
    books = stock.accounts(session)
    warehouse = _usable(session, body.warehouse_id)
    account = session.scalar(select(Account).where(Account.id == body.account_id))
    if account is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Account not found")
    if account.id == books.inventory.id:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Choose an account other than the inventory account",
        )
    if not account.is_active or has_children(session, account.id):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Choose an active account with no accounts under it",
        )
    items = _stock_items(session, [line.item_id for line in body.lines])
    places = tenant_money_places(session, actor.tenant_id)

    adjustment = StockAdjustment(
        number=journals.next_number(session, ADJUSTMENT),
        adjustment_date=body.adjustment_date,
        warehouse_id=warehouse.id,
        account_id=account.id,
        reason=body.reason or None,
        created_by_id=actor.user_id,
    )
    session.add(adjustment)
    session.flush()
    label = adjustment_label(adjustment)
    for number, line in enumerate(body.lines, start=1):
        item = items[line.item_id]
        if line.quantity > 0:
            each = (
                line.unit_cost
                if line.unit_cost is not None
                else stock.unit_cost(session, item, warehouse.id)
            )
            movement = stock.receive(
                session,
                item,
                warehouse.id,
                body.adjustment_date,
                line.quantity,
                round_money(each * line.quantity, places),
                source_type=ADJUSTMENT,
                source_id=adjustment.id,
                description=f"Adjustment {label}",
            )
        else:
            movement = stock.issue(
                session,
                item,
                warehouse.id,
                body.adjustment_date,
                -line.quantity,
                source_type=ADJUSTMENT,
                source_id=adjustment.id,
                description=f"Adjustment {label}",
            )
        adjustment.lines.append(
            StockAdjustmentLine(
                line_no=number, item_id=item.id, quantity=line.quantity, value=movement.value
            )
        )
    session.flush()

    net = sum((line.value for line in adjustment.lines), ZERO)
    if net:
        up, down = ("debit", "credit") if net > 0 else ("credit", "debit")
        entry = JournalEntry(
            entry_date=body.adjustment_date,
            description=(f"Stock adjustment {label}" + (f": {body.reason}" if body.reason else ""))[
                :500
            ],
            source_type=ADJUSTMENT,
            source_id=adjustment.id,
            created_by_id=actor.user_id,
            lines=[
                JournalLine(line_no=1, account_id=books.inventory.id, **{up: abs(net)}),
                JournalLine(line_no=2, account_id=account.id, **{down: abs(net)}),
            ],
        )
        session.add(entry)
        session.flush()
        journals.post_entry(session, actor, entry)
        adjustment.journal_entry_id = entry.id
        session.flush()
    audit(
        session,
        actor,
        "stock_adjustment.recorded",
        ADJUSTMENT,
        adjustment.id,
        {"number": label, "warehouse": warehouse.name, "value": f"{net:.4f}"},
    )
    return adjustment


def void_adjustment(
    session: Session, actor: Actor, adjustment: StockAdjustment, on: date
) -> StockAdjustment:
    """Moves the stock back and reverses the journal entry."""
    if adjustment.status is not StockDocumentStatus.POSTED:
        raise HTTPException(status.HTTP_409_CONFLICT, "This adjustment is already void")
    label = adjustment_label(adjustment)
    stock.undo_source(session, ADJUSTMENT, adjustment.id, on)
    if adjustment.journal_entry_id is not None:
        entry = journals.get_entry(session, adjustment.journal_entry_id, lock=True)
        journals.reverse_entry(
            session, actor, entry, on, f"Void of stock adjustment {label}", document=True
        )
    adjustment.status = StockDocumentStatus.VOID
    adjustment.voided_at = utcnow_seconds()
    session.flush()
    audit(
        session,
        actor,
        "stock_adjustment.voided",
        ADJUSTMENT,
        adjustment.id,
        {"number": label, "entry_date": str(on)},
    )
    return adjustment


def _warehouse_names(session: Session, warehouse_ids: set[int]) -> dict[int, str]:
    if not warehouse_ids:
        return {}
    rows = session.execute(
        select(Warehouse.id, Warehouse.name).where(Warehouse.id.in_(warehouse_ids))
    )
    return dict(rows.all())


def _items_of(session: Session, item_ids: set[int]) -> dict[int, Item]:
    if not item_ids:
        return {}
    return {item.id: item for item in session.scalars(select(Item).where(Item.id.in_(item_ids)))}


def _adjustment_fields(adjustment: StockAdjustment, names: dict[int, str]) -> dict:  # type: ignore[type-arg]
    return {
        "id": adjustment.id,
        "number": adjustment.number,
        "status": adjustment.status,
        "adjustment_date": adjustment.adjustment_date,
        "warehouse_id": adjustment.warehouse_id,
        "warehouse_name": names[adjustment.warehouse_id],
        "account_id": adjustment.account_id,
        "reason": adjustment.reason,
        "value": sum((line.value for line in adjustment.lines), ZERO),
    }


def to_adjustment_out(session: Session, adjustment: StockAdjustment) -> AdjustmentOut:
    names = _warehouse_names(session, {adjustment.warehouse_id})
    items = _items_of(session, {line.item_id for line in adjustment.lines})
    return AdjustmentOut(
        **_adjustment_fields(adjustment, names),
        journal_entry_id=adjustment.journal_entry_id,
        created_at=adjustment.created_at,
        voided_at=adjustment.voided_at,
        lines=[
            AdjustmentLineOut(
                id=line.id,
                line_no=line.line_no,
                item_id=line.item_id,
                item_code=items[line.item_id].code,
                item_name=items[line.item_id].name,
                quantity=line.quantity,
                value=line.value,
            )
            for line in adjustment.lines
        ],
    )


def list_adjustments(
    session: Session, *, limit: int, offset: int
) -> tuple[list[AdjustmentSummaryOut], int]:
    total = session.scalar(select(func.count(StockAdjustment.id))) or 0
    adjustments = list(
        session.scalars(
            select(StockAdjustment)
            .order_by(StockAdjustment.adjustment_date.desc(), StockAdjustment.id.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    names = _warehouse_names(session, {a.warehouse_id for a in adjustments})
    return [AdjustmentSummaryOut(**_adjustment_fields(a, names)) for a in adjustments], total


# --- Transfers -----------------------------------------------------------------------


def get_transfer(session: Session, transfer_id: int, *, lock: bool = False) -> StockTransfer:
    statement = select(StockTransfer).where(StockTransfer.id == transfer_id)
    if lock:
        statement = statement.with_for_update()
    transfer = session.scalar(statement)
    if transfer is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Stock transfer not found")
    return transfer


def record_transfer(session: Session, actor: Actor, body: TransferIn) -> StockTransfer:
    """Moves stock from one warehouse to another, at what it cost where it was."""
    source = _usable(session, body.from_warehouse_id)
    destination = _usable(session, body.to_warehouse_id)
    items = _stock_items(session, [line.item_id for line in body.lines])
    transfer = StockTransfer(
        number=journals.next_number(session, TRANSFER),
        transfer_date=body.transfer_date,
        from_warehouse_id=source.id,
        to_warehouse_id=destination.id,
        notes=body.notes or None,
        created_by_id=actor.user_id,
    )
    session.add(transfer)
    session.flush()
    label = transfer_label(transfer)
    for number, line in enumerate(body.lines, start=1):
        item = items[line.item_id]
        out = stock.issue(
            session,
            item,
            source.id,
            body.transfer_date,
            line.quantity,
            source_type=TRANSFER,
            source_id=transfer.id,
            description=f"Transfer {label} to {destination.name}"[:255],
        )
        stock.receive(
            session,
            item,
            destination.id,
            body.transfer_date,
            line.quantity,
            -out.value,
            source_type=TRANSFER,
            source_id=transfer.id,
            description=f"Transfer {label} from {source.name}"[:255],
        )
        transfer.lines.append(
            StockTransferLine(
                line_no=number, item_id=item.id, quantity=line.quantity, value=-out.value
            )
        )
    session.flush()
    audit(
        session,
        actor,
        "stock_transfer.recorded",
        TRANSFER,
        transfer.id,
        {"number": label, "from": source.name, "to": destination.name},
    )
    return transfer


def void_transfer(
    session: Session, actor: Actor, transfer: StockTransfer, on: date
) -> StockTransfer:
    """Moves the stock back to where it came from."""
    if transfer.status is not StockDocumentStatus.POSTED:
        raise HTTPException(status.HTTP_409_CONFLICT, "This transfer is already void")
    stock.undo_source(session, TRANSFER, transfer.id, on)
    transfer.status = StockDocumentStatus.VOID
    transfer.voided_at = utcnow_seconds()
    session.flush()
    audit(
        session,
        actor,
        "stock_transfer.voided",
        TRANSFER,
        transfer.id,
        {"number": transfer_label(transfer), "date": str(on)},
    )
    return transfer


def _transfer_fields(transfer: StockTransfer, names: dict[int, str]) -> dict:  # type: ignore[type-arg]
    return {
        "id": transfer.id,
        "number": transfer.number,
        "status": transfer.status,
        "transfer_date": transfer.transfer_date,
        "from_warehouse_id": transfer.from_warehouse_id,
        "from_warehouse_name": names[transfer.from_warehouse_id],
        "to_warehouse_id": transfer.to_warehouse_id,
        "to_warehouse_name": names[transfer.to_warehouse_id],
        "notes": transfer.notes,
        "value": sum((line.value for line in transfer.lines), ZERO),
    }


def to_transfer_out(session: Session, transfer: StockTransfer) -> TransferOut:
    names = _warehouse_names(session, {transfer.from_warehouse_id, transfer.to_warehouse_id})
    items = _items_of(session, {line.item_id for line in transfer.lines})
    return TransferOut(
        **_transfer_fields(transfer, names),
        created_at=transfer.created_at,
        voided_at=transfer.voided_at,
        lines=[
            TransferLineOut(
                id=line.id,
                line_no=line.line_no,
                item_id=line.item_id,
                item_code=items[line.item_id].code,
                item_name=items[line.item_id].name,
                quantity=line.quantity,
                value=line.value,
            )
            for line in transfer.lines
        ],
    )


def list_transfers(
    session: Session, *, limit: int, offset: int
) -> tuple[list[TransferSummaryOut], int]:
    total = session.scalar(select(func.count(StockTransfer.id))) or 0
    transfers = list(
        session.scalars(
            select(StockTransfer)
            .order_by(StockTransfer.transfer_date.desc(), StockTransfer.id.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    names = _warehouse_names(
        session,
        {t.from_warehouse_id for t in transfers} | {t.to_warehouse_id for t in transfers},
    )
    return [TransferSummaryOut(**_transfer_fields(t, names)) for t in transfers], total
