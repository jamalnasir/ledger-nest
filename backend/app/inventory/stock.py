"""The stock itself: settings, warehouses, and the movements that add and take away.

Every change of stock goes through `receive`, `issue` or `undo`, which keep the level
of each item in each warehouse equal to the sum of its movements. Callers post the
value each of them returns to the ledger, so the inventory account agrees as well.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.inventory.models import (
    CostingMethod,
    InventorySettings,
    StockLevel,
    StockMovement,
    Warehouse,
)
from app.inventory.schemas import InventorySettingsIn, InventorySettingsOut, WarehouseIn
from app.items.models import Item
from app.ledger.accounts import has_children
from app.ledger.common import Actor, audit
from app.ledger.documents import round_money, tenant_money_places
from app.ledger.models import Account, AccountType

ZERO = Decimal(0)
# Accounts of the default chart, used until others are chosen.
DEFAULT_INVENTORY_CODE = "1200"
DEFAULT_COGS_CODE = "5000"


def show(quantity: Decimal) -> str:
    """A quantity without trailing zeros: 12, 0.5."""
    return f"{quantity.normalize():f}"


# --- Settings ------------------------------------------------------------------------


@dataclass(frozen=True)
class Accounts:
    method: CostingMethod
    inventory: Account
    cogs: Account


def _find_settings(session: Session) -> InventorySettings | None:
    return session.scalar(select(InventorySettings))


def costing_method(session: Session) -> CostingMethod:
    settings = _find_settings(session)
    return CostingMethod.AVERAGE if settings is None else settings.costing_method


def _account(
    session: Session, account_id: int | None, code: str, kind: AccountType
) -> Account | None:
    if account_id is not None:
        return session.scalar(select(Account).where(Account.id == account_id))
    return session.scalar(select(Account).where(Account.code == code, Account.type == kind))


def find_accounts(session: Session) -> tuple[CostingMethod, Account | None, Account | None]:
    settings = _find_settings(session)
    return (
        CostingMethod.AVERAGE if settings is None else settings.costing_method,
        _account(
            session,
            None if settings is None else settings.inventory_account_id,
            DEFAULT_INVENTORY_CODE,
            AccountType.ASSET,
        ),
        _account(
            session,
            None if settings is None else settings.cogs_account_id,
            DEFAULT_COGS_CODE,
            AccountType.EXPENSE,
        ),
    )


def accounts(session: Session) -> Accounts:
    """How stock is costed and where it is posted. Refuses if an account is missing."""
    method, inventory, cogs = find_accounts(session)
    if inventory is None or cogs is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Choose the inventory and cost of goods sold accounts in the inventory settings first",
        )
    return Accounts(method, inventory, cogs)


def has_movements(session: Session, item_id: int | None = None) -> bool:
    statement = select(StockMovement.id).limit(1)
    if item_id is not None:
        statement = statement.where(StockMovement.item_id == item_id)
    return session.scalar(statement) is not None


def settings_out(session: Session) -> InventorySettingsOut:
    method, inventory, cogs = find_accounts(session)
    return InventorySettingsOut(
        costing_method=method,
        inventory_account_id=None if inventory is None else inventory.id,
        cogs_account_id=None if cogs is None else cogs.id,
        method_locked=has_movements(session),
    )


def update_settings(
    session: Session, actor: Actor, body: InventorySettingsIn
) -> InventorySettingsOut:
    """Chooses the costing method and the accounts.

    Neither the method nor the inventory account can change once stock has moved: what is
    on hand was valued and posted with them.
    """
    method, inventory, _ = find_accounts(session)
    moved = has_movements(session)
    if moved and body.costing_method is not method:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "The costing method cannot change once stock has been received",
        )
    if moved and inventory is not None and body.inventory_account_id != inventory.id:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "The inventory account cannot change once stock has been received",
        )
    for account_id, kind, words in (
        (body.inventory_account_id, AccountType.ASSET, "The inventory account must be an asset"),
        (
            body.cogs_account_id,
            AccountType.EXPENSE,
            "The cost of goods sold account must be an expense",
        ),
    ):
        account = session.scalar(select(Account).where(Account.id == account_id))
        if account is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Account not found")
        if account.type is not kind:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{words} account")
        if not account.is_active or has_children(session, account.id):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "Choose an active account with no accounts under it",
            )
    settings = session.scalar(select(InventorySettings).with_for_update())
    if settings is None:
        settings = InventorySettings()
        session.add(settings)
    settings.costing_method = body.costing_method
    settings.inventory_account_id = body.inventory_account_id
    settings.cogs_account_id = body.cogs_account_id
    session.flush()
    audit(
        session,
        actor,
        "inventory_settings.updated",
        "inventory_settings",
        settings.id,
        body.model_dump(mode="json"),
    )
    return settings_out(session)


# --- Warehouses ----------------------------------------------------------------------


def list_warehouses(session: Session) -> list[Warehouse]:
    return list(session.scalars(select(Warehouse).order_by(Warehouse.code)))


def get_warehouse(session: Session, warehouse_id: int, *, lock: bool = False) -> Warehouse:
    statement = select(Warehouse).where(Warehouse.id == warehouse_id)
    if lock:
        statement = statement.with_for_update()
    warehouse = session.scalar(statement)
    if warehouse is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Warehouse not found")
    return warehouse


def default_warehouse(session: Session) -> Warehouse:
    """The warehouse used when none is named. The first time, one is made."""
    warehouse = session.scalar(
        select(Warehouse)
        .where(Warehouse.is_active)
        .order_by(Warehouse.is_default.desc(), Warehouse.id)
        .limit(1)
    )
    if warehouse is None:
        warehouse = Warehouse(code="MAIN", name="Main warehouse", is_default=True)
        session.add(warehouse)
        session.flush()
    return warehouse


def check_warehouses(session: Session, warehouse_ids: Iterable[int | None]) -> None:
    """Refuses a line that names a warehouse this company does not have."""
    wanted = {warehouse_id for warehouse_id in warehouse_ids if warehouse_id is not None}
    if not wanted:
        return
    found = set(session.scalars(select(Warehouse.id).where(Warehouse.id.in_(wanted))))
    if wanted - found:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "A line uses an unknown warehouse"
        )


def _check_code(session: Session, code: str, *, except_id: int | None = None) -> None:
    existing = session.scalar(select(Warehouse.id).where(Warehouse.code == code))
    if existing is not None and existing != except_id:
        raise HTTPException(status.HTTP_409_CONFLICT, f"The code {code} is already in use")


def _set_warehouse(session: Session, warehouse: Warehouse, body: WarehouseIn) -> None:
    warehouse.code, warehouse.name = body.code, body.name
    warehouse.address = body.address or None
    warehouse.is_active = body.is_active
    if body.is_default and not body.is_active:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "The default warehouse must be active"
        )
    if body.is_default:
        for other in session.scalars(select(Warehouse).where(Warehouse.is_default)):
            other.is_default = False
    warehouse.is_default = body.is_default


def create_warehouse(session: Session, actor: Actor, body: WarehouseIn) -> Warehouse:
    _check_code(session, body.code)
    warehouse = Warehouse()
    _set_warehouse(session, warehouse, body)
    session.add(warehouse)
    session.flush()
    audit(session, actor, "warehouse.created", "warehouse", warehouse.id, {"code": warehouse.code})
    return warehouse


def update_warehouse(
    session: Session, actor: Actor, warehouse: Warehouse, body: WarehouseIn
) -> Warehouse:
    _check_code(session, body.code, except_id=warehouse.id)
    if not body.is_active and stock_in_warehouse(session, warehouse.id):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This warehouse still holds stock. Transfer or adjust it away first.",
        )
    _set_warehouse(session, warehouse, body)
    session.flush()
    audit(session, actor, "warehouse.updated", "warehouse", warehouse.id, {"code": warehouse.code})
    return warehouse


def delete_warehouse(session: Session, actor: Actor, warehouse: Warehouse) -> None:
    used = session.scalar(
        select(StockMovement.id).where(StockMovement.warehouse_id == warehouse.id).limit(1)
    )
    if used is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Stock has moved through this warehouse. Make it inactive instead of deleting it.",
        )
    audit(session, actor, "warehouse.deleted", "warehouse", warehouse.id, {"code": warehouse.code})
    session.delete(warehouse)


def stock_in_warehouse(session: Session, warehouse_id: int) -> bool:
    found = session.scalar(
        select(StockLevel.id)
        .where(StockLevel.warehouse_id == warehouse_id, StockLevel.quantity > 0)
        .limit(1)
    )
    return found is not None


def _usable_warehouse(session: Session, warehouse_id: int) -> Warehouse:
    warehouse = get_warehouse(session, warehouse_id)
    if not warehouse.is_active:
        raise HTTPException(status.HTTP_409_CONFLICT, f"The warehouse {warehouse.name} is inactive")
    return warehouse


# --- Items ---------------------------------------------------------------------------


def lock_items(session: Session, item_ids: Iterable[int]) -> dict[int, Item]:
    """Locks the items, in one order, so two documents moving the same stock take turns."""
    wanted = sorted(set(item_ids))
    if not wanted:
        return {}
    items = session.scalars(
        select(Item).where(Item.id.in_(wanted)).order_by(Item.id).with_for_update()
    )
    return {item.id: item for item in items}


def tracked_item_ids(session: Session, item_ids: Iterable[int | None]) -> set[int]:
    wanted = {item_id for item_id in item_ids if item_id is not None}
    if not wanted:
        return set()
    return set(session.scalars(select(Item.id).where(Item.id.in_(wanted), Item.track_stock)))


def _name(item: Item) -> str:
    return f"{item.code} {item.name}"


# --- Movements -----------------------------------------------------------------------


def _level(session: Session, item_id: int, warehouse_id: int) -> StockLevel:
    level = session.scalar(
        select(StockLevel)
        .where(StockLevel.item_id == item_id, StockLevel.warehouse_id == warehouse_id)
        .with_for_update()
    )
    if level is None:
        level = StockLevel(item_id=item_id, warehouse_id=warehouse_id, quantity=ZERO, value=ZERO)
        session.add(level)
        session.flush()
    return level


def unit_cost(session: Session, item: Item, warehouse_id: int) -> Decimal:
    """What one of the item is worth now: the average of what is on hand, or failing
    that what the last receipt cost, or the item's purchase price.
    """
    level = session.scalar(
        select(StockLevel).where(
            StockLevel.item_id == item.id, StockLevel.warehouse_id == warehouse_id
        )
    )
    if level is not None and level.quantity > 0:
        return level.value / level.quantity
    last = session.scalar(
        select(StockMovement)
        .where(StockMovement.item_id == item.id, StockMovement.quantity > 0)
        .order_by(StockMovement.id.desc())
        .limit(1)
    )
    if last is not None:
        return last.value / last.quantity
    return item.purchase_price or ZERO


def receive(
    session: Session,
    item: Item,
    warehouse_id: int,
    on: date,
    quantity: Decimal,
    value: Decimal,
    *,
    source_type: str,
    source_id: int,
    description: str | None = None,
    reverses_id: int | None = None,
) -> StockMovement:
    """Puts `quantity` of a locked item into a warehouse, worth `value` in all."""
    _usable_warehouse(session, warehouse_id)
    level = _level(session, item.id, warehouse_id)
    level.quantity += quantity
    level.value += value
    fifo = costing_method(session) is CostingMethod.FIFO
    movement = StockMovement(
        item_id=item.id,
        warehouse_id=warehouse_id,
        movement_date=on,
        quantity=quantity,
        value=value,
        remaining_quantity=quantity if fifo else ZERO,
        remaining_value=value if fifo else ZERO,
        source_type=source_type,
        source_id=source_id,
        description=description,
        reverses_id=reverses_id,
    )
    session.add(movement)
    session.flush()
    return movement


def _take_layers(
    session: Session, item_id: int, warehouse_id: int, quantity: Decimal, places: int
) -> Decimal:
    """First in, first out: uses up the oldest receipts and returns what they cost."""
    layers = session.scalars(
        select(StockMovement)
        .where(
            StockMovement.item_id == item_id,
            StockMovement.warehouse_id == warehouse_id,
            StockMovement.remaining_quantity > 0,
        )
        .order_by(StockMovement.id)
        .with_for_update()
    )
    cost, left = ZERO, quantity
    for layer in layers:
        if left <= 0:
            break
        taken = min(left, layer.remaining_quantity)
        # Taking all of a layer takes all of its value, so rounding leaves nothing behind.
        worth = (
            layer.remaining_value
            if taken == layer.remaining_quantity
            else round_money(layer.remaining_value * taken / layer.remaining_quantity, places)
        )
        layer.remaining_quantity -= taken
        layer.remaining_value -= worth
        cost += worth
        left -= taken
    return cost


def issue(
    session: Session,
    item: Item,
    warehouse_id: int,
    on: date,
    quantity: Decimal,
    *,
    source_type: str,
    source_id: int,
    description: str | None = None,
) -> StockMovement:
    """Takes `quantity` of a locked item out of a warehouse, at cost.

    The movement's value is negative: what was taken out was worth that much.
    """
    warehouse = get_warehouse(session, warehouse_id)
    level = _level(session, item.id, warehouse_id)
    if quantity > level.quantity:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"{warehouse.name} has {show(level.quantity)} of {_name(item)}, "
            f"and {show(quantity)} is needed",
        )
    places = tenant_money_places(session)
    if quantity == level.quantity:
        cost = level.value
        if costing_method(session) is CostingMethod.FIFO:
            _take_layers(session, item.id, warehouse_id, quantity, places)
    elif costing_method(session) is CostingMethod.FIFO:
        cost = _take_layers(session, item.id, warehouse_id, quantity, places)
    else:
        cost = round_money(level.value * quantity / level.quantity, places)
    level.quantity -= quantity
    level.value -= cost
    movement = StockMovement(
        item_id=item.id,
        warehouse_id=warehouse_id,
        movement_date=on,
        quantity=-quantity,
        value=-cost,
        source_type=source_type,
        source_id=source_id,
        description=description,
    )
    session.add(movement)
    session.flush()
    return movement


def _gone_since(session: Session, movement: StockMovement) -> bool:
    """Whether any of the item has left the warehouse since `movement` came in.

    With average costing, what left took a share of this receipt's cost with it, so the
    receipt can no longer be taken back at what it was worth. A movement that was itself
    undone, or that undoes another, changed nothing and does not count.
    """
    undone = select(StockMovement.reverses_id).where(StockMovement.reverses_id.is_not(None))
    found = session.scalar(
        select(StockMovement.id)
        .where(
            StockMovement.item_id == movement.item_id,
            StockMovement.warehouse_id == movement.warehouse_id,
            StockMovement.id > movement.id,
            StockMovement.quantity < 0,
            StockMovement.reverses_id.is_(None),
            StockMovement.id.not_in(undone),
        )
        .limit(1)
    )
    return found is not None


def undo(session: Session, movement: StockMovement, on: date) -> StockMovement | None:
    """Cancels a movement with its opposite, worth exactly the same.

    Stock that went out always comes back. Stock that came in can be taken back only
    while it is all still there, untouched.
    """
    already = session.scalar(
        select(StockMovement.id).where(StockMovement.reverses_id == movement.id).limit(1)
    )
    if already is not None:
        return None
    item = lock_items(session, [movement.item_id])[movement.item_id]
    description = f"Undo: {movement.description}"[:255] if movement.description else None
    if movement.quantity < 0:
        return receive(
            session,
            item,
            movement.warehouse_id,
            on,
            -movement.quantity,
            -movement.value,
            source_type=movement.source_type,
            source_id=movement.source_id,
            description=description,
            reverses_id=movement.id,
        )
    level = _level(session, item.id, movement.warehouse_id)
    fifo = costing_method(session) is CostingMethod.FIFO
    untouched = (
        movement.remaining_quantity == movement.quantity
        if fifo
        else not _gone_since(session, movement)
    )
    if not untouched or level.quantity < movement.quantity or level.value < movement.value:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Some of the {show(movement.quantity)} of {_name(item)} this brought in has since "
            "been sold, moved or adjusted, so it cannot be undone. Record a return or a stock "
            "adjustment instead.",
        )
    level.quantity -= movement.quantity
    level.value -= movement.value
    movement.remaining_quantity = ZERO
    movement.remaining_value = ZERO
    opposite = StockMovement(
        item_id=item.id,
        warehouse_id=movement.warehouse_id,
        movement_date=on,
        quantity=-movement.quantity,
        value=-movement.value,
        source_type=movement.source_type,
        source_id=movement.source_id,
        description=description,
        reverses_id=movement.id,
    )
    session.add(opposite)
    session.flush()
    return opposite


def undo_source(session: Session, source_type: str, source_id: int, on: date) -> None:
    """Undoes every movement a document made, when the document is voided."""
    movements = list(
        session.scalars(
            select(StockMovement)
            .where(
                StockMovement.source_type == source_type,
                StockMovement.source_id == source_id,
                StockMovement.reverses_id.is_(None),
            )
            .order_by(StockMovement.id.desc())
        )
    )
    lock_items(session, [movement.item_id for movement in movements])
    # What came in is taken back first: that is the step that can be refused.
    for movement in sorted(movements, key=lambda m: m.quantity < 0):
        undo(session, movement, on)


def on_hand(session: Session, item_ids: Iterable[int] | None = None) -> dict[int, Decimal]:
    """The quantity of each item in all warehouses together."""
    statement = select(StockLevel.item_id, func.sum(StockLevel.quantity)).group_by(
        StockLevel.item_id
    )
    if item_ids is not None:
        ids = list(item_ids)
        if not ids:
            return {}
        statement = statement.where(StockLevel.item_id.in_(ids))
    return {item_id: Decimal(quantity or 0) for item_id, quantity in session.execute(statement)}
