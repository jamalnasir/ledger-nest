from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.audit.service import RequestInfo, RequestInfoDep
from app.core.db import utcnow
from app.inventory import documents, reports, stock
from app.inventory.schemas import (
    AdjustmentIn,
    AdjustmentOut,
    AdjustmentPageOut,
    InventorySettingsIn,
    InventorySettingsOut,
    MovementPageOut,
    StockOut,
    TransferIn,
    TransferOut,
    TransferPageOut,
    VoidStockDocumentIn,
    WarehouseIn,
    WarehouseOut,
)
from app.items.service import get_item
from app.ledger.common import Actor
from app.tenancy.deps import TenantAccess, TenantAccessDep, require_level
from app.tenancy.models import Level

router = APIRouter(prefix="/inventory", tags=["inventory"])

ViewAccess = Annotated[TenantAccess, Depends(require_level("inventory", Level.VIEW))]
ClerkAccess = Annotated[TenantAccess, Depends(require_level("inventory", Level.DRAFT))]
# Adjustments and transfers take effect as they are recorded, so they need the right to post.
PostAccess = Annotated[TenantAccess, Depends(require_level("inventory", Level.POST))]
AdminAccess = Annotated[TenantAccess, Depends(require_level("inventory", Level.ADMIN))]

Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0)]


def _actor(access: TenantAccess, info: RequestInfo) -> Actor:
    return Actor(
        tenant_id=access.tenant.id,
        company_id=access.company.id,
        user_id=access.user.id,
        info=info,
        post_limit=access.post_limit,
    )


def _warehouse_out(warehouse: object) -> WarehouseOut:
    return WarehouseOut.model_validate(warehouse, from_attributes=True)


# Anyone in the company may read these: a bill shows which account stock is bought into.
@router.get("/settings", response_model=InventorySettingsOut)
def get_settings(access: TenantAccessDep) -> InventorySettingsOut:
    return stock.settings_out(access.session)


@router.put("/settings", response_model=InventorySettingsOut)
def update_settings(
    body: InventorySettingsIn, access: AdminAccess, info: RequestInfoDep
) -> InventorySettingsOut:
    out = stock.update_settings(access.session, _actor(access, info), body)
    access.session.commit()
    return out


# Anyone in the company may read the warehouses: invoices and bills name them on lines.
@router.get("/warehouses", response_model=list[WarehouseOut])
def list_warehouses(access: TenantAccessDep) -> list[WarehouseOut]:
    return [_warehouse_out(warehouse) for warehouse in stock.list_warehouses(access.session)]


@router.post("/warehouses", response_model=WarehouseOut, status_code=status.HTTP_201_CREATED)
def create_warehouse(body: WarehouseIn, access: ClerkAccess, info: RequestInfoDep) -> WarehouseOut:
    warehouse = stock.create_warehouse(access.session, _actor(access, info), body)
    access.session.commit()
    return _warehouse_out(warehouse)


@router.put("/warehouses/{warehouse_id}", response_model=WarehouseOut)
def update_warehouse(
    warehouse_id: int, body: WarehouseIn, access: ClerkAccess, info: RequestInfoDep
) -> WarehouseOut:
    warehouse = stock.get_warehouse(access.session, warehouse_id, lock=True)
    stock.update_warehouse(access.session, _actor(access, info), warehouse, body)
    access.session.commit()
    return _warehouse_out(warehouse)


@router.delete("/warehouses/{warehouse_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_warehouse(warehouse_id: int, access: ClerkAccess, info: RequestInfoDep) -> None:
    warehouse = stock.get_warehouse(access.session, warehouse_id, lock=True)
    stock.delete_warehouse(access.session, _actor(access, info), warehouse)
    access.session.commit()


@router.get("/stock", response_model=StockOut)
def get_stock(
    access: ViewAccess, as_of: date | None = None, warehouse_id: int | None = None
) -> StockOut:
    """Stock on hand and its value: now, or on the day given."""
    return reports.stock_report(
        access.session, utcnow().date(), as_of=as_of, warehouse_id=warehouse_id
    )


@router.get("/items/{item_id}/movements", response_model=MovementPageOut)
def list_item_movements(
    item_id: int,
    access: ViewAccess,
    warehouse_id: int | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> MovementPageOut:
    get_item(access.session, item_id)
    return reports.item_movements(
        access.session, item_id, warehouse_id=warehouse_id, limit=limit, offset=offset
    )


@router.get("/adjustments", response_model=AdjustmentPageOut)
def list_adjustments(
    access: ViewAccess, limit: Limit = 50, offset: Offset = 0
) -> AdjustmentPageOut:
    items, total = documents.list_adjustments(access.session, limit=limit, offset=offset)
    return AdjustmentPageOut(items=items, total=total)


@router.post("/adjustments", response_model=AdjustmentOut, status_code=status.HTTP_201_CREATED)
def record_adjustment(
    body: AdjustmentIn, access: PostAccess, info: RequestInfoDep
) -> AdjustmentOut:
    adjustment = documents.record_adjustment(access.session, _actor(access, info), body)
    access.session.commit()
    return documents.to_adjustment_out(access.session, adjustment)


@router.get("/adjustments/{adjustment_id}", response_model=AdjustmentOut)
def get_adjustment(adjustment_id: int, access: ViewAccess) -> AdjustmentOut:
    adjustment = documents.get_adjustment(access.session, adjustment_id)
    return documents.to_adjustment_out(access.session, adjustment)


@router.post("/adjustments/{adjustment_id}/void", response_model=AdjustmentOut)
def void_adjustment(
    adjustment_id: int, body: VoidStockDocumentIn, access: PostAccess, info: RequestInfoDep
) -> AdjustmentOut:
    adjustment = documents.get_adjustment(access.session, adjustment_id, lock=True)
    documents.void_adjustment(access.session, _actor(access, info), adjustment, body.entry_date)
    access.session.commit()
    return documents.to_adjustment_out(access.session, adjustment)


@router.get("/transfers", response_model=TransferPageOut)
def list_transfers(access: ViewAccess, limit: Limit = 50, offset: Offset = 0) -> TransferPageOut:
    items, total = documents.list_transfers(access.session, limit=limit, offset=offset)
    return TransferPageOut(items=items, total=total)


@router.post("/transfers", response_model=TransferOut, status_code=status.HTTP_201_CREATED)
def record_transfer(body: TransferIn, access: PostAccess, info: RequestInfoDep) -> TransferOut:
    transfer = documents.record_transfer(access.session, _actor(access, info), body)
    access.session.commit()
    return documents.to_transfer_out(access.session, transfer)


@router.get("/transfers/{transfer_id}", response_model=TransferOut)
def get_transfer(transfer_id: int, access: ViewAccess) -> TransferOut:
    transfer = documents.get_transfer(access.session, transfer_id)
    return documents.to_transfer_out(access.session, transfer)


@router.post("/transfers/{transfer_id}/void", response_model=TransferOut)
def void_transfer(
    transfer_id: int, body: VoidStockDocumentIn, access: PostAccess, info: RequestInfoDep
) -> TransferOut:
    transfer = documents.get_transfer(access.session, transfer_id, lock=True)
    documents.void_transfer(access.session, _actor(access, info), transfer, body.entry_date)
    access.session.commit()
    return documents.to_transfer_out(access.session, transfer)
