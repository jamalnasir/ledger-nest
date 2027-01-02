from collections.abc import Callable
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status

from app.audit.service import RequestInfo, RequestInfoDep
from app.core.db import utcnow
from app.items import service
from app.items.schemas import ItemIn, ItemOut, ItemReportOut
from app.ledger.common import Actor
from app.tenancy.deps import TenantAccess, TenantAccessDep, require_level
from app.tenancy.models import Level

router = APIRouter(prefix="/items", tags=["items"])


def _sales_or_purchases(minimum: Level) -> Callable[[TenantAccess], TenantAccess]:
    """Items serve both sides, so the level in either sales or purchases counts."""

    def dependency(access: TenantAccessDep) -> TenantAccess:
        if max(access.level("sales"), access.level("purchases")) < minimum:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN, "Your role does not let you do this with items"
            )
        return access

    return dependency


ViewAccess = Annotated[TenantAccess, Depends(_sales_or_purchases(Level.VIEW))]
EditAccess = Annotated[TenantAccess, Depends(_sales_or_purchases(Level.DRAFT))]
ReportsAccess = Annotated[TenantAccess, Depends(require_level("reports", Level.VIEW))]


def _actor(access: TenantAccess, info: RequestInfo) -> Actor:
    return Actor(
        tenant_id=access.tenant.id,
        company_id=access.company.id,
        user_id=access.user.id,
        info=info,
        post_limit=access.post_limit,
    )


@router.get("", response_model=list[ItemOut])
def list_items(access: ViewAccess, active_only: bool = False) -> list[ItemOut]:
    items = service.list_items(access.session, active_only=active_only)
    return service.items_out(access.session, items)


@router.post("", response_model=ItemOut, status_code=status.HTTP_201_CREATED)
def create_item(body: ItemIn, access: EditAccess, info: RequestInfoDep) -> ItemOut:
    item = service.create_item(access.session, _actor(access, info), body)
    access.session.commit()
    return service.to_item_out(item)


@router.get("/report", response_model=ItemReportOut)
def get_item_report(
    access: ReportsAccess, date_from: date | None = None, date_to: date | None = None
) -> ItemReportOut:
    """Quantities and amounts sold and bought of each item (this calendar year so far if
    the dates are left out).
    """
    today = utcnow().date()
    return service.item_report(
        access.session, date_from or date(today.year, 1, 1), date_to or today
    )


@router.put("/{item_id}", response_model=ItemOut)
def update_item(item_id: int, body: ItemIn, access: EditAccess, info: RequestInfoDep) -> ItemOut:
    item = service.get_item(access.session, item_id, lock=True)
    service.update_item(access.session, _actor(access, info), item, body)
    access.session.commit()
    return service.items_out(access.session, [item])[0]


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_item(item_id: int, access: EditAccess, info: RequestInfoDep) -> None:
    item = service.get_item(access.session, item_id, lock=True)
    service.delete_item(access.session, _actor(access, info), item)
    access.session.commit()
