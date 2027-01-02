from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.audit.service import RequestInfo, RequestInfoDep
from app.currency import service
from app.currency.schemas import (
    ExposureOut,
    RateLookupOut,
    RevaluationIn,
    RevaluationOut,
    VoidIn,
)
from app.ledger.common import Actor
from app.tenancy.deps import TenantAccess, TenantAccessDep, require_level
from app.tenancy.models import Level

router = APIRouter(prefix="/currency", tags=["currency"])

ViewAccess = Annotated[TenantAccess, Depends(require_level("ledger", Level.VIEW))]
PostAccess = Annotated[TenantAccess, Depends(require_level("ledger", Level.POST))]


def _actor(access: TenantAccess, info: RequestInfo) -> Actor:
    return Actor(
        tenant_id=access.tenant.id,
        company_id=access.company.id,
        user_id=access.user.id,
        info=info,
        post_limit=access.post_limit,
    )


# Anyone in the company may ask: invoices, bills and payments start from this rate.
@router.get("/rate", response_model=RateLookupOut)
def get_last_rate(
    access: TenantAccessDep, currency: Annotated[str, Query(pattern=r"^[A-Z]{3}$")]
) -> RateLookupOut:
    """The rate last used for a currency, to start a new document from."""
    return RateLookupOut(currency=currency, rate=service.last_rate(access.session, currency))


@router.get("/exposure", response_model=list[ExposureOut])
def get_exposure(access: ViewAccess) -> list[ExposureOut]:
    """What is owed to and by the company in each foreign currency."""
    return service.exposure(access.session)


@router.get("/revaluations", response_model=list[RevaluationOut])
def list_revaluations(access: ViewAccess) -> list[RevaluationOut]:
    return service.list_revaluations(access.session)


@router.post("/revaluations", response_model=RevaluationOut, status_code=status.HTTP_201_CREATED)
def revalue(body: RevaluationIn, access: PostAccess, info: RequestInfoDep) -> RevaluationOut:
    revaluation = service.revalue(access.session, _actor(access, info), body)
    access.session.commit()
    return service.to_out(revaluation)


@router.post("/revaluations/{revaluation_id}/void", response_model=RevaluationOut)
def void_revaluation(
    revaluation_id: int, body: VoidIn, access: PostAccess, info: RequestInfoDep
) -> RevaluationOut:
    revaluation = service.get_revaluation(access.session, revaluation_id, lock=True)
    service.void_revaluation(access.session, _actor(access, info), revaluation, body.entry_date)
    access.session.commit()
    return service.to_out(revaluation)
