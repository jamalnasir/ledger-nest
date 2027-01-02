from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, Response, status

from app.audit.service import RequestInfo, RequestInfoDep
from app.core.db import utcnow
from app.ledger.common import Actor
from app.sales import invoices, quotations
from app.sales.quotation_schemas import QuotationIn, QuotationOut, QuotationPageOut
from app.sales.schemas import InvoiceOut
from app.tenancy.deps import TenantAccess, require_level
from app.tenancy.models import Level

router = APIRouter(prefix="/sales/quotations", tags=["sales"])

TenantAccessDep = Annotated[TenantAccess, Depends(require_level("sales", Level.VIEW))]
ClerkAccess = Annotated[TenantAccess, Depends(require_level("sales", Level.DRAFT))]
# Today where the person is; near midnight that is not the server's day.
Today = Annotated[date | None, Query(alias="today")]


def _actor(access: TenantAccess, info: RequestInfo) -> Actor:
    return Actor(
        tenant_id=access.tenant.id,
        company_id=access.company.id,
        user_id=access.user.id,
        info=info,
        post_limit=access.post_limit,
    )


def _out(access: TenantAccess, quotation_id: int, today: date | None) -> QuotationOut:
    quotation = quotations.get_quotation(access.session, quotation_id)
    return quotations.to_quotation_out(access.session, quotation, today or utcnow().date())


@router.get("", response_model=QuotationPageOut)
def list_quotations(
    access: TenantAccessDep,
    customer_id: int | None = None,
    today: Today = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> QuotationPageOut:
    items, total = quotations.list_quotations(
        access.session,
        customer_id=customer_id,
        today=today or utcnow().date(),
        limit=limit,
        offset=offset,
    )
    return QuotationPageOut(items=items, total=total)


@router.post("", response_model=QuotationOut, status_code=status.HTTP_201_CREATED)
def create_quotation(body: QuotationIn, access: ClerkAccess, info: RequestInfoDep) -> QuotationOut:
    """Creates a draft quotation."""
    quotation = quotations.create_draft(access.session, _actor(access, info), body)
    access.session.commit()
    return _out(access, quotation.id, None)


@router.get("/{quotation_id}", response_model=QuotationOut)
def get_quotation(quotation_id: int, access: TenantAccessDep, today: Today = None) -> QuotationOut:
    return _out(access, quotation_id, today)


@router.put("/{quotation_id}", response_model=QuotationOut)
def update_quotation(
    quotation_id: int, body: QuotationIn, access: ClerkAccess, info: RequestInfoDep
) -> QuotationOut:
    """Replaces a draft. A quotation that was sent cannot be changed."""
    quotation = quotations.get_quotation(access.session, quotation_id, lock=True)
    quotations.update_draft(access.session, _actor(access, info), quotation, body)
    access.session.commit()
    return _out(access, quotation_id, None)


@router.delete("/{quotation_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_quotation(quotation_id: int, access: ClerkAccess) -> None:
    quotation = quotations.get_quotation(access.session, quotation_id, lock=True)
    quotations.delete_draft(access.session, quotation)
    access.session.commit()


@router.post("/{quotation_id}/send", response_model=QuotationOut)
def send_quotation(quotation_id: int, access: ClerkAccess, info: RequestInfoDep) -> QuotationOut:
    """Gives the quotation its number. It posts nothing, so preparing rights are enough."""
    quotation = quotations.get_quotation(access.session, quotation_id, lock=True)
    quotations.send(access.session, _actor(access, info), quotation)
    access.session.commit()
    return _out(access, quotation_id, None)


@router.post("/{quotation_id}/accept", response_model=QuotationOut)
def accept_quotation(quotation_id: int, access: ClerkAccess, info: RequestInfoDep) -> QuotationOut:
    quotation = quotations.get_quotation(access.session, quotation_id, lock=True)
    quotations.answer(access.session, _actor(access, info), quotation, accepted=True)
    access.session.commit()
    return _out(access, quotation_id, None)


@router.post("/{quotation_id}/decline", response_model=QuotationOut)
def decline_quotation(quotation_id: int, access: ClerkAccess, info: RequestInfoDep) -> QuotationOut:
    quotation = quotations.get_quotation(access.session, quotation_id, lock=True)
    quotations.answer(access.session, _actor(access, info), quotation, accepted=False)
    access.session.commit()
    return _out(access, quotation_id, None)


@router.post(
    "/{quotation_id}/invoice", response_model=InvoiceOut, status_code=status.HTTP_201_CREATED
)
def invoice_quotation(quotation_id: int, access: ClerkAccess, info: RequestInfoDep) -> InvoiceOut:
    """Makes a draft invoice from the quotation, with the same lines."""
    quotation = quotations.get_quotation(access.session, quotation_id, lock=True)
    invoice = quotations.convert_to_invoice(access.session, _actor(access, info), quotation)
    access.session.commit()
    return invoices.to_invoice_out(access.session, invoice)


@router.get("/{quotation_id}/pdf", response_class=Response)
def get_quotation_pdf(quotation_id: int, access: TenantAccessDep) -> Response:
    quotation = quotations.get_quotation(access.session, quotation_id)
    filename, content = quotations.render_pdf(access.session, quotation)
    return Response(
        content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
