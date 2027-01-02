from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.approvals import service
from app.approvals.schemas import (
    ApprovalStatusOut,
    DecisionIn,
    RequestIn,
    RequestOut,
    RuleIn,
    RuleOut,
)
from app.audit.service import RequestInfo, RequestInfoDep
from app.ledger.common import Actor
from app.tenancy.deps import TenantAccess, TenantAccessDep, require_role
from app.tenancy.models import Role

router = APIRouter(prefix="/approvals", tags=["approvals"])

AdminAccess = Annotated[TenantAccess, Depends(require_role(Role.ADMIN))]


def _actor(access: TenantAccess, info: RequestInfo) -> Actor:
    return Actor(
        tenant_id=access.tenant.id,
        company_id=access.company.id,
        user_id=access.user.id,
        info=info,
    )


@router.get("/rules", response_model=list[RuleOut])
def list_rules(access: TenantAccessDep) -> list[RuleOut]:
    return service.list_rules(access.session)


@router.put("/rules", response_model=list[RuleOut])
def save_rule(body: RuleIn, access: AdminAccess, info: RequestInfoDep) -> list[RuleOut]:
    """Sets the rule for one kind of document."""
    service.save_rule(access.session, _actor(access, info), body)
    access.session.commit()
    return service.list_rules(access.session)


@router.get("/status", response_model=ApprovalStatusOut)
def get_status(kind: str, document_id: int, access: TenantAccessDep) -> ApprovalStatusOut:
    """Whether a document needs approval, and where its request stands."""
    return service.status_of(access.session, kind, document_id, access.role, access.user.id)


@router.get("/requests", response_model=list[RequestOut])
def list_requests(access: TenantAccessDep, pending_only: bool = True) -> list[RequestOut]:
    return service.list_requests(
        access.session, access.role, access.user.id, pending_only=pending_only
    )


@router.post("/requests", response_model=RequestOut, status_code=status.HTTP_201_CREATED)
def ask(body: RequestIn, access: TenantAccessDep, info: RequestInfoDep) -> RequestOut:
    request = service.ask(
        access.session, _actor(access, info), body.kind, body.document_id, body.note
    )
    access.session.commit()
    return service.requests_out(access.session, [request], access.role, access.user.id)[0]


def _decide(
    request_id: int, body: DecisionIn, access: TenantAccess, info: RequestInfo, approve: bool
) -> RequestOut:
    request = service.get_request(access.session, request_id)
    service.decide(
        access.session, _actor(access, info), request, access.role, approve=approve, note=body.note
    )
    access.session.commit()
    return service.requests_out(access.session, [request], access.role, access.user.id)[0]


@router.post("/requests/{request_id}/approve", response_model=RequestOut)
def approve(
    request_id: int, body: DecisionIn, access: TenantAccessDep, info: RequestInfoDep
) -> RequestOut:
    return _decide(request_id, body, access, info, True)


@router.post("/requests/{request_id}/reject", response_model=RequestOut)
def reject(
    request_id: int, body: DecisionIn, access: TenantAccessDep, info: RequestInfoDep
) -> RequestOut:
    return _decide(request_id, body, access, info, False)
