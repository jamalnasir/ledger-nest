from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from app.audit.service import RequestInfo, RequestInfoDep
from app.core import mail
from app.core.db import SessionDep
from app.core.rate_limit import RateLimiterDep
from app.ledger.common import Actor
from app.portal import service
from app.portal.models import PartyKind
from app.portal.schemas import (
    CheckoutOut,
    FakeCompleteIn,
    GatewaySettingsIn,
    GatewaySettingsOut,
    LinkCreatedOut,
    LinkIn,
    LinkOut,
    PortalOut,
)
from app.sales import invoices
from app.tenancy.deps import TenantAccess, TenantAccessDep, require_role
from app.tenancy.models import Level, Role

router = APIRouter(tags=["portal"])

AdminAccess = Annotated[TenantAccess, Depends(require_role(Role.ADMIN))]
# A visitor with a link is nobody we know: what one address may ask for is limited.
PORTAL_LIMIT, PORTAL_WINDOW = 120, 60


def _actor(access: TenantAccess, info: RequestInfo) -> Actor:
    return Actor(
        tenant_id=access.tenant.id,
        company_id=access.company.id,
        user_id=access.user.id,
        info=info,
    )


def _check_may_share(access: TenantAccess, kind: PartyKind) -> None:
    module = "sales" if kind is PartyKind.CUSTOMER else "purchases"
    if access.level(module) < Level.DRAFT:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role does not let you share this")


def _limit(limiter: RateLimiterDep, info: RequestInfo) -> None:
    if limiter.hit(f"portal:{info.ip_address}", PORTAL_WINDOW) > PORTAL_LIMIT:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Too many requests. Try again soon.")


# --- For members: links and the payment provider --------------------------------------


@router.get("/portal-links", response_model=list[LinkOut])
def list_links(access: TenantAccessDep) -> list[LinkOut]:
    return [
        link
        for link in service.list_links(access.session)
        if access.level("sales" if link.party_kind is PartyKind.CUSTOMER else "purchases")
        >= Level.VIEW
    ]


@router.post("/portal-links", response_model=LinkCreatedOut, status_code=status.HTTP_201_CREATED)
def create_link(body: LinkIn, access: TenantAccessDep, info: RequestInfoDep) -> LinkCreatedOut:
    """Makes a link to a customer's or vendor's portal. Its address is shown this once."""
    _check_may_share(access, body.party_kind)
    link, url = service.create_link(access.session, _actor(access, info), body)
    access.session.commit()
    return LinkCreatedOut(**service.links_out(access.session, [link])[0].model_dump(), url=url)


@router.delete("/portal-links/{link_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_link(link_id: int, access: AdminAccess, info: RequestInfoDep) -> None:
    service.revoke_link(access.session, _actor(access, info), link_id)
    access.session.commit()


@router.get("/gateway/settings", response_model=GatewaySettingsOut)
def get_gateway_settings(access: AdminAccess) -> GatewaySettingsOut:
    return service.settings_out(access.session)


@router.put("/gateway/settings", response_model=GatewaySettingsOut)
def save_gateway_settings(
    body: GatewaySettingsIn, access: AdminAccess, info: RequestInfoDep
) -> GatewaySettingsOut:
    out = service.save_settings(access.session, _actor(access, info), body)
    access.session.commit()
    return out


# --- For visitors with a link --------------------------------------------------------


@router.get("/portal/{token}", response_model=PortalOut)
def open_portal(
    token: str, session: SessionDep, limiter: RateLimiterDep, info: RequestInfoDep
) -> PortalOut:
    _limit(limiter, info)
    link = service.open_link(session, token)
    view = service.portal_view(session, link)
    session.commit()
    return view


@router.get("/portal/{token}/invoices/{invoice_id}/pdf")
def download_invoice(
    token: str, invoice_id: int, session: SessionDep, limiter: RateLimiterDep, info: RequestInfoDep
) -> Response:
    _limit(limiter, info)
    link = service.open_link(session, token)
    invoice = service.portal_invoice(session, link, invoice_id)
    actor = Actor(tenant_id=link.tenant_id, company_id=link.company_id)
    filename, content = invoices.render_pdf(session, actor, invoice)
    return Response(
        content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/portal/{token}/invoices/{invoice_id}/pay", response_model=CheckoutOut)
def pay_invoice(
    token: str, invoice_id: int, session: SessionDep, limiter: RateLimiterDep, info: RequestInfoDep
) -> CheckoutOut:
    """Opens the provider's payment page for what is owed on one of the customer's invoices."""
    _limit(limiter, info)
    link = service.open_link(session, token)
    invoice = service.portal_invoice(session, link, invoice_id)
    url = service.start_checkout(session, invoice, mail.link(f"/portal/{token}"))
    session.commit()
    return CheckoutOut(url=url)


# --- For the payment provider --------------------------------------------------------


@router.post("/gateway/webhooks/{company_id}", status_code=status.HTTP_200_OK)
async def receive_webhook(
    company_id: int, request: Request, session: SessionDep
) -> dict[str, bool]:
    """Where the provider says a payment went through. The signature is checked against
    the company's own secret before anything is recorded.
    """
    body = await request.body()
    headers = {name.lower(): value for name, value in request.headers.items()}
    recorded = service.handle_webhook(session, company_id, headers, body)
    session.commit()
    return {"recorded": recorded}


@router.post("/gateway/test/{company_id}/complete")
def complete_test_payment(
    company_id: int,
    body: FakeCompleteIn,
    session: SessionDep,
    limiter: RateLimiterDep,
    info: RequestInfoDep,
) -> dict[str, bool]:
    """The test provider's "Pay" button. It works only for a company using that provider."""
    _limit(limiter, info)
    gateway = service.bind_company(session, company_id)
    if gateway.provider != "fake" or not gateway.is_enabled:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    recorded = service.complete(session, gateway, body.reference)
    session.commit()
    return {"recorded": recorded}
