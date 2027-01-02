from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.audit.service import RequestInfo, RequestInfoDep
from app.ledger.common import Actor
from app.purchases import bills, orders
from app.purchases.order_schemas import OrderIn, OrderOut, OrderPageOut
from app.purchases.schemas import BillOut
from app.tenancy.deps import TenantAccess, require_level
from app.tenancy.models import Level

router = APIRouter(prefix="/purchases/orders", tags=["purchases"])

# What a member needs in this module: to read, to prepare records, to post, to administer.
TenantAccessDep = Annotated[TenantAccess, Depends(require_level("purchases", Level.VIEW))]
ClerkAccess = Annotated[TenantAccess, Depends(require_level("purchases", Level.DRAFT))]
AccountantAccess = Annotated[TenantAccess, Depends(require_level("purchases", Level.POST))]
AdminAccess = Annotated[TenantAccess, Depends(require_level("purchases", Level.ADMIN))]


def _actor(access: TenantAccess, info: RequestInfo) -> Actor:
    return Actor(
        tenant_id=access.tenant.id,
        company_id=access.company.id,
        user_id=access.user.id,
        info=info,
        post_limit=access.post_limit,
    )


@router.get("", response_model=OrderPageOut)
def list_orders(
    access: TenantAccessDep,
    vendor_id: int | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> OrderPageOut:
    items, total = orders.list_orders(
        access.session, vendor_id=vendor_id, limit=limit, offset=offset
    )
    return OrderPageOut(items=items, total=total)


@router.post("", response_model=OrderOut, status_code=status.HTTP_201_CREATED)
def create_order(body: OrderIn, access: ClerkAccess, info: RequestInfoDep) -> OrderOut:
    """Creates a draft purchase order."""
    order = orders.create_draft(access.session, _actor(access, info), body)
    access.session.commit()
    return orders.to_order_out(access.session, order)


@router.get("/{order_id}", response_model=OrderOut)
def get_order(order_id: int, access: TenantAccessDep) -> OrderOut:
    return orders.to_order_out(access.session, orders.get_order(access.session, order_id))


@router.put("/{order_id}", response_model=OrderOut)
def update_order(
    order_id: int, body: OrderIn, access: ClerkAccess, info: RequestInfoDep
) -> OrderOut:
    """Replaces a draft. An approved order cannot be changed."""
    order = orders.get_order(access.session, order_id, lock=True)
    orders.update_draft(access.session, _actor(access, info), order, body)
    access.session.commit()
    return orders.to_order_out(access.session, order)


@router.delete("/{order_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_order(order_id: int, access: ClerkAccess) -> None:
    order = orders.get_order(access.session, order_id, lock=True)
    orders.delete_draft(access.session, order)
    access.session.commit()


@router.post("/{order_id}/approve", response_model=OrderOut)
def approve_order(order_id: int, access: AccountantAccess, info: RequestInfoDep) -> OrderOut:
    """Gives the order its number. It commits the organisation to the purchase."""
    order = orders.get_order(access.session, order_id, lock=True)
    orders.approve(access.session, _actor(access, info), order)
    access.session.commit()
    return orders.to_order_out(access.session, order)


@router.post("/{order_id}/cancel", response_model=OrderOut)
def cancel_order(order_id: int, access: AccountantAccess, info: RequestInfoDep) -> OrderOut:
    order = orders.get_order(access.session, order_id, lock=True)
    orders.cancel(access.session, _actor(access, info), order)
    access.session.commit()
    return orders.to_order_out(access.session, order)


@router.post("/{order_id}/bill", response_model=BillOut, status_code=status.HTTP_201_CREATED)
def bill_order(order_id: int, access: ClerkAccess, info: RequestInfoDep) -> BillOut:
    """Makes a draft bill from an approved order, with the same lines."""
    order = orders.get_order(access.session, order_id, lock=True)
    bill = orders.convert_to_bill(access.session, _actor(access, info), order)
    access.session.commit()
    return bills.to_bill_out(access.session, bill)
