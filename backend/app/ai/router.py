from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status

from app.ai import service
from app.ai.schemas import (
    AccountSuggestionsIn,
    AccountSuggestionsOut,
    AiConnectionIn,
    AiConnectionOut,
    AiEnabledIn,
    AiRunPageOut,
    AiStatusOut,
    AiTestOut,
    BankSuggestionOut,
    DocumentIn,
    DocumentProposalOut,
)
from app.audit.service import RequestInfo, RequestInfoDep
from app.banking import statements
from app.ledger.common import Actor
from app.tenancy.deps import AdminAccess, TenantAccess, TenantAccessDep, require_level
from app.tenancy.models import Level

router = APIRouter(prefix="/ai", tags=["ai"])

# A proposal is something to prepare a record from, so preparing rights are asked for.
PurchasesDraft = Annotated[TenantAccess, Depends(require_level("purchases", Level.DRAFT))]
BankingDraft = Annotated[TenantAccess, Depends(require_level("banking", Level.DRAFT))]


def _actor(access: TenantAccess, info: RequestInfo) -> Actor:
    return Actor(
        tenant_id=access.tenant.id,
        company_id=access.company.id,
        user_id=access.user.id,
        info=info,
        post_limit=access.post_limit,
    )


@router.get("/status", response_model=AiStatusOut)
def get_status(access: TenantAccessDep) -> AiStatusOut:
    """Whether AI features can be used in the company being worked in."""
    return service.ai_status(access.session)


@router.get("/connection", response_model=AiConnectionOut)
def get_connection(access: AdminAccess) -> AiConnectionOut:
    """Which AI provider answers for this company, and the providers that can be connected."""
    return service.connection_out(access.session)


@router.put("/connection", response_model=AiConnectionOut)
def put_connection(
    body: AiConnectionIn, access: AdminAccess, info: RequestInfoDep
) -> AiConnectionOut:
    """Connects Claude, OpenAI, Gemini or DeepSeek with the company's own API key.

    The key is stored encrypted and never returned. What the AI features read is then
    sent to that provider, under the company's own account with it.
    """
    connection = service.connect(access.session, _actor(access, info), body)
    access.session.commit()
    return connection


@router.delete("/connection", response_model=AiConnectionOut)
def delete_connection(access: AdminAccess, info: RequestInfoDep) -> AiConnectionOut:
    """Removes the company's own connection and its key."""
    connection = service.disconnect(access.session, _actor(access, info))
    access.session.commit()
    return connection


@router.put("/enabled", response_model=AiStatusOut)
def set_enabled(body: AiEnabledIn, access: AdminAccess, info: RequestInfoDep) -> AiStatusOut:
    """Allows or stops AI features for the company being worked in."""
    status_now = service.set_enabled(access.session, _actor(access, info), body.enabled)
    access.session.commit()
    return status_now


@router.post("/connection/test", response_model=AiTestOut)
def test_connection(access: AdminAccess) -> AiTestOut:
    """Asks the provider one small question to show the key and model work."""
    return service.test_connection(access.session)


@router.post("/documents/read", response_model=DocumentProposalOut)
def read_document(
    body: DocumentIn, access: PurchasesDraft, info: RequestInfoDep
) -> DocumentProposalOut:
    """Reads a vendor's bill or a receipt and proposes what to enter from it.

    Nothing is saved but the record of the call: the proposal is opened as a draft bill or
    an expense, and a person saves that. The file is sent to the server's AI provider and
    is not kept here.
    """
    proposal = service.read_document(access.session, _actor(access, info), body)
    access.session.commit()
    return proposal


@router.post("/accounts/suggest", response_model=AccountSuggestionsOut)
def suggest_accounts(
    body: AccountSuggestionsIn, access: TenantAccessDep, info: RequestInfoDep
) -> AccountSuggestionsOut:
    """Proposes an account for each line description."""
    if access.level(body.side) < Level.DRAFT:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Your role does not let you prepare records here"
        )
    suggestions = service.suggest_accounts(access.session, _actor(access, info), body)
    access.session.commit()
    return suggestions


@router.post("/bank-lines/{line_id}/suggest", response_model=BankSuggestionOut)
def suggest_bank_match(
    line_id: int, access: BankingDraft, info: RequestInfoDep
) -> BankSuggestionOut:
    """Proposes what a bank statement line is. Matching it stays a separate step."""
    line = statements.get_line(access.session, line_id)
    suggestion = service.suggest_bank_match(access.session, _actor(access, info), line)
    access.session.commit()
    return suggestion


@router.get("/runs", response_model=AiRunPageOut)
def list_runs(
    access: AdminAccess,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AiRunPageOut:
    """Every question put to an AI model for this company, newest first."""
    items, total = service.list_runs(access.session, limit=limit, offset=offset)
    return AiRunPageOut(items=items, total=total)
