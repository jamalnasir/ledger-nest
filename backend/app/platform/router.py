from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.audit.service import RequestInfoDep
from app.auth.deps import CurrentUser
from app.auth.models import User
from app.core.db import SessionDep
from app.platform import service
from app.platform.schemas import (
    PlanIn,
    PlanOut,
    PlatformOrganisationIn,
    PlatformOrganisationOut,
    PlatformOrganisationPageOut,
    PlatformSummaryOut,
)

router = APIRouter(prefix="/platform", tags=["platform"])


def require_platform_admin(user: CurrentUser) -> User:
    """The people who run the service. To everyone else this area does not exist."""
    if not user.is_platform_admin:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    return user


PlatformAdmin = Annotated[User, Depends(require_platform_admin)]


@router.get("/summary", response_model=PlatformSummaryOut)
def get_summary(admin: PlatformAdmin, session: SessionDep) -> PlatformSummaryOut:
    return service.summary(session)


@router.get("/plans", response_model=list[PlanOut])
def list_plans(admin: PlatformAdmin, session: SessionDep) -> list[PlanOut]:
    return service.list_plans(session)


@router.post("/plans", response_model=PlanOut, status_code=status.HTTP_201_CREATED)
def create_plan(body: PlanIn, admin: PlatformAdmin, session: SessionDep) -> PlanOut:
    plan = service.save_plan(session, body)
    session.commit()
    return plan


@router.put("/plans/{plan_id}", response_model=PlanOut)
def update_plan(plan_id: int, body: PlanIn, admin: PlatformAdmin, session: SessionDep) -> PlanOut:
    plan = service.save_plan(session, body, plan_id)
    session.commit()
    return plan


@router.get("/organisations", response_model=PlatformOrganisationPageOut)
def list_organisations(
    admin: PlatformAdmin,
    session: SessionDep,
    query: str | None = None,
    limit: Annotated[int, Query(ge=1, le=100)] = 25,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PlatformOrganisationPageOut:
    """Every organisation, newest first, with its plan and what it uses. Not its books:
    a platform admin sees how much is used, never what was entered.
    """
    items, total = service.list_organisations(session, query=query, limit=limit, offset=offset)
    return PlatformOrganisationPageOut(items=items, total=total)


@router.patch("/organisations/{tenant_id}", response_model=PlatformOrganisationOut)
def update_organisation(
    tenant_id: int,
    body: PlatformOrganisationIn,
    admin: PlatformAdmin,
    session: SessionDep,
    info: RequestInfoDep,
) -> PlatformOrganisationOut:
    """Changes an organisation's plan, trial or features, or suspends it."""
    tenant = service.get_organisation(session, tenant_id)
    updated = service.update_organisation(session, tenant, body, actor=admin, info=info)
    session.commit()
    return updated
