from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.audit.service import RequestInfo, RequestInfoDep
from app.budgets import service
from app.budgets.schemas import (
    BudgetCreateIn,
    BudgetIn,
    BudgetOut,
    BudgetReportOut,
    BudgetSummaryOut,
)
from app.ledger.common import Actor
from app.tenancy.deps import TenantAccess, require_level
from app.tenancy.models import Level

router = APIRouter(prefix="/budgets", tags=["budgets"])

# A budget posts nothing, so preparing one needs no right to post.
ViewAccess = Annotated[TenantAccess, Depends(require_level("reports", Level.VIEW))]
EditAccess = Annotated[TenantAccess, Depends(require_level("ledger", Level.DRAFT))]


def _actor(access: TenantAccess, info: RequestInfo) -> Actor:
    return Actor(
        tenant_id=access.tenant.id,
        company_id=access.company.id,
        user_id=access.user.id,
        info=info,
    )


@router.get("", response_model=list[BudgetSummaryOut])
def list_budgets(access: ViewAccess) -> list[BudgetSummaryOut]:
    return service.list_budgets(access.session)


@router.post("", response_model=BudgetOut, status_code=status.HTTP_201_CREATED)
def create_budget(body: BudgetCreateIn, access: EditAccess, info: RequestInfoDep) -> BudgetOut:
    budget = service.create_budget(access.session, _actor(access, info), body)
    access.session.commit()
    return service.to_budget_out(access.session, budget)


@router.get("/{budget_id}", response_model=BudgetOut)
def get_budget(budget_id: int, access: ViewAccess) -> BudgetOut:
    return service.to_budget_out(access.session, service.get_budget(access.session, budget_id))


@router.put("/{budget_id}", response_model=BudgetOut)
def update_budget(
    budget_id: int, body: BudgetIn, access: EditAccess, info: RequestInfoDep
) -> BudgetOut:
    budget = service.get_budget(access.session, budget_id, lock=True)
    service.update_budget(access.session, _actor(access, info), budget, body)
    access.session.commit()
    return service.to_budget_out(access.session, budget)


@router.delete("/{budget_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_budget(budget_id: int, access: EditAccess, info: RequestInfoDep) -> None:
    budget = service.get_budget(access.session, budget_id, lock=True)
    service.delete_budget(access.session, _actor(access, info), budget)
    access.session.commit()


@router.get("/{budget_id}/report", response_model=BudgetReportOut)
def get_report(budget_id: int, access: ViewAccess, date_to: date | None = None) -> BudgetReportOut:
    """Budget against actual, from the start of the budget's year to `date_to`."""
    return service.report(access.session, service.get_budget(access.session, budget_id), date_to)
