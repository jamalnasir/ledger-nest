from typing import Annotated

from fastapi import APIRouter, Depends, Response, status

from app.audit.service import RequestInfo, RequestInfoDep
from app.ledger.common import Actor
from app.payroll import service
from app.payroll.schemas import (
    PayrollPostIn,
    PayrollRunIn,
    PayrollRunOut,
    PayrollSummaryOut,
    VoidIn,
)
from app.tenancy.deps import TenantAccess, require_level
from app.tenancy.models import Level

router = APIRouter(prefix="/payroll", tags=["payroll"])

# Pay is sensitive: it follows the ledger's levels, not those of sales or purchases.
ViewAccess = Annotated[TenantAccess, Depends(require_level("ledger", Level.VIEW))]
ClerkAccess = Annotated[TenantAccess, Depends(require_level("ledger", Level.DRAFT))]
PostAccess = Annotated[TenantAccess, Depends(require_level("ledger", Level.POST))]


def _actor(access: TenantAccess, info: RequestInfo) -> Actor:
    return Actor(
        tenant_id=access.tenant.id,
        company_id=access.company.id,
        user_id=access.user.id,
        info=info,
        post_limit=access.post_limit,
    )


@router.get("/runs", response_model=list[PayrollSummaryOut])
def list_runs(access: ViewAccess) -> list[PayrollSummaryOut]:
    return service.list_runs(access.session)


@router.post("/runs", response_model=PayrollRunOut, status_code=status.HTTP_201_CREATED)
def receive_run(
    body: PayrollRunIn, access: ClerkAccess, info: RequestInfoDep, response: Response
) -> PayrollRunOut:
    """Takes in a payroll run as a draft, from an HR system or typed in.

    With a `source` and an `external_id`, sending the same run again returns the one
    already received (status 200) instead of a second one.
    """
    existing = service.find_received(access.session, body.source, body.external_id)
    if existing is not None:
        response.status_code = status.HTTP_200_OK
        return service.to_run_out(existing)
    run = service.receive(access.session, _actor(access, info), body)
    access.session.commit()
    return service.to_run_out(run)


@router.get("/runs/{run_id}", response_model=PayrollRunOut)
def get_run(run_id: int, access: ViewAccess) -> PayrollRunOut:
    return service.to_run_out(service.get_run(access.session, run_id))


@router.delete("/runs/{run_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_run(run_id: int, access: ClerkAccess, info: RequestInfoDep) -> None:
    run = service.get_run(access.session, run_id, lock=True)
    service.delete_draft(access.session, _actor(access, info), run)
    access.session.commit()


@router.post("/runs/{run_id}/post", response_model=PayrollRunOut)
def post_run(
    run_id: int, body: PayrollPostIn, access: PostAccess, info: RequestInfoDep
) -> PayrollRunOut:
    run = service.get_run(access.session, run_id, lock=True)
    service.post_run(access.session, _actor(access, info), run, body)
    access.session.commit()
    return service.to_run_out(run)


@router.post("/runs/{run_id}/void", response_model=PayrollRunOut)
def void_run(run_id: int, body: VoidIn, access: PostAccess, info: RequestInfoDep) -> PayrollRunOut:
    run = service.get_run(access.session, run_id, lock=True)
    service.void_run(access.session, _actor(access, info), run, body.entry_date)
    access.session.commit()
    return service.to_run_out(run)
