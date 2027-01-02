from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.audit.service import RequestInfo, RequestInfoDep
from app.automation import service
from app.automation.schemas import RuleIn, RuleOut, RunOut
from app.ledger.common import Actor
from app.tenancy.deps import TenantAccess, require_role
from app.tenancy.models import Role

router = APIRouter(prefix="/automation", tags=["automation"])

# A rule acts without anyone watching, so setting one up is for admins.
AdminAccess = Annotated[TenantAccess, Depends(require_role(Role.ADMIN))]


def _actor(access: TenantAccess, info: RequestInfo) -> Actor:
    return Actor(
        tenant_id=access.tenant.id,
        company_id=access.company.id,
        user_id=access.user.id,
        info=info,
    )


@router.get("/rules", response_model=list[RuleOut])
def list_rules(access: AdminAccess) -> list[RuleOut]:
    return service.list_rules(access.session)


@router.post("/rules", response_model=RuleOut, status_code=status.HTTP_201_CREATED)
def create_rule(body: RuleIn, access: AdminAccess, info: RequestInfoDep) -> RuleOut:
    rule = service.create_rule(access.session, _actor(access, info), body)
    access.session.commit()
    return service.to_out(rule)


@router.put("/rules/{rule_id}", response_model=RuleOut)
def update_rule(rule_id: int, body: RuleIn, access: AdminAccess, info: RequestInfoDep) -> RuleOut:
    rule = service.get_rule(access.session, rule_id, lock=True)
    service.update_rule(access.session, _actor(access, info), rule, body)
    access.session.commit()
    return service.to_out(rule)


@router.delete("/rules/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_rule(rule_id: int, access: AdminAccess, info: RequestInfoDep) -> None:
    rule = service.get_rule(access.session, rule_id, lock=True)
    service.delete_rule(access.session, _actor(access, info), rule)
    access.session.commit()


@router.post("/rules/{rule_id}/run", response_model=RunOut)
def run_rule(rule_id: int, access: AdminAccess, info: RequestInfoDep) -> RunOut:
    """Runs a rule now, without waiting for the daily run."""
    rule = service.get_rule(access.session, rule_id, lock=True)
    result = service.run_rule(access.session, _actor(access, info), rule)
    access.session.commit()
    return RunOut(rule_id=rule.id, result=result)
