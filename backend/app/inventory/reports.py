"""Stock on hand and its value, and the history of one item."""

from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.inventory import stock
from app.inventory.models import StockLevel, StockMovement
from app.inventory.schemas import (
    MovementOut,
    MovementPageOut,
    StockOut,
    StockRowOut,
    StockWarehouseOut,
)
from app.items.models import Item
from app.ledger.reports import net_by_account

ZERO = Decimal(0)


def stock_report(
    session: Session, today: date, *, as_of: date | None = None, warehouse_id: int | None = None
) -> StockOut:
    """What there is of each stock item and what it is worth, now or on an earlier day.

    For an earlier day the figures are added up from the movements dated up to it.
    """
    if as_of is None:
        statement = select(
            StockLevel.item_id, StockLevel.warehouse_id, StockLevel.quantity, StockLevel.value
        )
        if warehouse_id is not None:
            statement = statement.where(StockLevel.warehouse_id == warehouse_id)
    else:
        statement = (
            select(
                StockMovement.item_id,
                StockMovement.warehouse_id,
                func.sum(StockMovement.quantity),
                func.sum(StockMovement.value),
            )
            .where(StockMovement.movement_date <= as_of)
            .group_by(StockMovement.item_id, StockMovement.warehouse_id)
        )
        if warehouse_id is not None:
            statement = statement.where(StockMovement.warehouse_id == warehouse_id)

    held: dict[int, list[StockWarehouseOut]] = {}
    for item_id, place, quantity, value in session.execute(statement):
        if quantity or value:
            held.setdefault(item_id, []).append(
                StockWarehouseOut(
                    warehouse_id=place, quantity=Decimal(quantity), value=Decimal(value)
                )
            )

    rows = []
    items = session.scalars(select(Item).where(Item.track_stock).order_by(Item.code))
    for item in items:
        places = sorted(held.get(item.id, []), key=lambda place: place.warehouse_id)
        if not places and not item.is_active:
            continue
        quantity = sum((place.quantity for place in places), ZERO)
        value = sum((place.value for place in places), ZERO)
        rows.append(
            StockRowOut(
                item_id=item.id,
                code=item.code,
                name=item.name,
                unit=item.unit,
                quantity=quantity,
                value=value,
                average_cost=value / quantity if quantity else ZERO,
                reorder_level=item.reorder_level,
                is_low=item.reorder_level is not None and quantity <= item.reorder_level,
                warehouses=places,
            )
        )

    ledger_value = None
    if warehouse_id is None:
        _, inventory, _ = stock.find_accounts(session)
        if inventory is not None:
            balances = net_by_account(session, date_to=as_of or today, include_closing=True)
            ledger_value = balances.get(inventory.id, ZERO)
    return StockOut(
        as_of=as_of or today,
        rows=rows,
        total_value=sum((row.value for row in rows), ZERO),
        ledger_value=ledger_value,
    )


def item_movements(
    session: Session, item_id: int, *, warehouse_id: int | None, limit: int, offset: int
) -> MovementPageOut:
    """An item's movements, the newest first, each with what was on hand after it."""
    filters = [StockMovement.item_id == item_id]
    if warehouse_id is not None:
        filters.append(StockMovement.warehouse_id == warehouse_id)
    total = session.scalar(select(func.count(StockMovement.id)).where(*filters)) or 0
    movements = list(
        session.scalars(
            select(StockMovement)
            .where(*filters)
            .order_by(StockMovement.id.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    if not movements:
        return MovementPageOut(items=[], total=total)
    # What was on hand after the newest movement shown: everything up to it.
    quantity, value = session.execute(
        select(func.sum(StockMovement.quantity), func.sum(StockMovement.value)).where(
            *filters, StockMovement.id <= movements[0].id
        )
    ).one()
    quantity, value = Decimal(quantity or 0), Decimal(value or 0)
    rows = []
    for movement in movements:
        rows.append(
            MovementOut(
                id=movement.id,
                movement_date=movement.movement_date,
                warehouse_id=movement.warehouse_id,
                quantity=movement.quantity,
                value=movement.value,
                balance_quantity=quantity,
                balance_value=value,
                source_type=movement.source_type,
                source_id=movement.source_id,
                description=movement.description,
                is_undo=movement.reverses_id is not None,
            )
        )
        quantity -= movement.quantity
        value -= movement.value
    return MovementPageOut(items=rows, total=total)
