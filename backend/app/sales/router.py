from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from sqlalchemy.exc import IntegrityError

from app.audit.service import RequestInfo, RequestInfoDep
from app.core import mail
from app.core.config import get_settings as app_settings
from app.core.db import utcnow
from app.ledger.common import Actor
from app.platform.limits import check_feature
from app.sales import customers, invoices, payments, reports, settings
from app.sales.models import InvoiceKind, InvoiceStatus
from app.sales.schemas import (
    AgedReceivablesOut,
    ApplyIn,
    CustomerIn,
    CustomerOut,
    CustomerStatementOut,
    InvoiceCreateIn,
    InvoiceIn,
    InvoiceOut,
    InvoicePageOut,
    InvoiceSummaryOut,
    PaymentIn,
    PaymentOut,
    PaymentPageOut,
    SalesSettingsIn,
    SalesSettingsOut,
    SendIn,
    SendOut,
    TaxRateIn,
    TaxRateOut,
    UnapplyIn,
    VoidIn,
)
from app.tenancy.deps import TenantAccess, require_level
from app.tenancy.models import Level

router = APIRouter(prefix="/sales", tags=["sales"])

# What a member needs in this module: to read, to prepare records, to post, to administer.
TenantAccessDep = Annotated[TenantAccess, Depends(require_level("sales", Level.VIEW))]
ClerkAccess = Annotated[TenantAccess, Depends(require_level("sales", Level.DRAFT))]
AccountantAccess = Annotated[TenantAccess, Depends(require_level("sales", Level.POST))]
AdminAccess = Annotated[TenantAccess, Depends(require_level("sales", Level.ADMIN))]

Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0)]


def _actor(access: TenantAccess, info: RequestInfo) -> Actor:
    return Actor(
        tenant_id=access.tenant.id,
        company_id=access.company.id,
        user_id=access.user.id,
        info=info,
        post_limit=access.post_limit,
    )


# --- Customers -----------------------------------------------------------------------


@router.get("/customers", response_model=list[CustomerOut])
def list_customers(access: TenantAccessDep) -> list[CustomerOut]:
    return customers.list_customers(access.session)


@router.post("/customers", response_model=CustomerOut, status_code=status.HTTP_201_CREATED)
def create_customer(body: CustomerIn, access: ClerkAccess, info: RequestInfoDep) -> CustomerOut:
    customer = customers.create_customer(access.session, _actor(access, info), body)
    access.session.commit()
    return customers.to_customer_out(customer)


@router.put("/customers/{customer_id}", response_model=CustomerOut)
def update_customer(
    customer_id: int, body: CustomerIn, access: ClerkAccess, info: RequestInfoDep
) -> CustomerOut:
    customer = customers.get_customer(access.session, customer_id, lock=True)
    customers.update_customer(access.session, _actor(access, info), customer, body)
    access.session.commit()
    owed = customers.balances(access.session).get(customer.id)
    return customers.to_customer_out(customer, owed or Decimal(0))


@router.delete("/customers/{customer_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_customer(customer_id: int, access: ClerkAccess, info: RequestInfoDep) -> None:
    customer = customers.get_customer(access.session, customer_id, lock=True)
    customers.delete_customer(access.session, _actor(access, info), customer)
    access.session.commit()


@router.get("/customers/{customer_id}/open-invoices", response_model=list[InvoiceSummaryOut])
def list_open_invoices(customer_id: int, access: TenantAccessDep) -> list[InvoiceSummaryOut]:
    """The customer's posted invoices that still have something to pay."""
    customers.get_customer(access.session, customer_id)
    return invoices.open_invoices(access.session, customer_id)


@router.get("/customers/{customer_id}/statement", response_model=CustomerStatementOut)
def get_customer_statement(
    customer_id: int,
    access: TenantAccessDep,
    date_from: date | None = None,
    date_to: date | None = None,
    currency: Annotated[str | None, Query(pattern=r"^[A-Z]{3}$")] = None,
) -> CustomerStatementOut:
    """The customer's invoices, credit notes and payments between two dates, with a
    running balance (this calendar year so far if the dates are left out).
    """
    customer = customers.get_customer(access.session, customer_id)
    today = utcnow().date()
    start, end = date_from or date(today.year, 1, 1), date_to or today
    if start > end:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "The start date is after the end date"
        )
    return reports.customer_statement(access.session, customer, start, end, currency)


# --- Tax rates and settings ----------------------------------------------------------


@router.get("/tax-rates", response_model=list[TaxRateOut])
def list_tax_rates(access: TenantAccessDep) -> list[TaxRateOut]:
    return settings.tax_rates_out(access.session, settings.list_tax_rates(access.session))


@router.post("/tax-rates", response_model=TaxRateOut, status_code=status.HTTP_201_CREATED)
def create_tax_rate(body: TaxRateIn, access: AccountantAccess, info: RequestInfoDep) -> TaxRateOut:
    rate = settings.create_tax_rate(access.session, _actor(access, info), body)
    access.session.commit()
    return settings.tax_rates_out(access.session, [rate])[0]


@router.put("/tax-rates/{rate_id}", response_model=TaxRateOut)
def update_tax_rate(
    rate_id: int, body: TaxRateIn, access: AccountantAccess, info: RequestInfoDep
) -> TaxRateOut:
    rate = settings.get_tax_rate(access.session, rate_id, lock=True)
    settings.update_tax_rate(access.session, _actor(access, info), rate, body)
    access.session.commit()
    return settings.tax_rates_out(access.session, [rate])[0]


@router.delete("/tax-rates/{rate_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_tax_rate(rate_id: int, access: AccountantAccess, info: RequestInfoDep) -> None:
    rate = settings.get_tax_rate(access.session, rate_id, lock=True)
    settings.delete_tax_rate(access.session, _actor(access, info), rate)
    access.session.commit()


@router.get("/settings", response_model=SalesSettingsOut)
def get_settings(access: TenantAccessDep) -> SalesSettingsOut:
    account = settings.find_receivable_account(access.session)
    return SalesSettingsOut(receivable_account_id=None if account is None else account.id)


@router.put("/settings", response_model=SalesSettingsOut)
def update_settings(
    body: SalesSettingsIn, access: AccountantAccess, info: RequestInfoDep
) -> SalesSettingsOut:
    """Chooses the account new invoices are posted to. Posted invoices keep theirs."""
    account = settings.set_receivable_account(
        access.session, _actor(access, info), body.receivable_account_id
    )
    access.session.commit()
    return SalesSettingsOut(receivable_account_id=account.id)


# --- Invoices ------------------------------------------------------------------------


def _require_accountant(access: TenantAccess) -> None:
    if access.level("sales") < Level.POST:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role does not let you post")


@router.get("/invoices", response_model=InvoicePageOut)
def list_invoices(
    access: TenantAccessDep,
    kind: InvoiceKind | None = None,
    invoice_status: Annotated[InvoiceStatus | None, Query(alias="status")] = None,
    customer_id: int | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> InvoicePageOut:
    """Invoices and credit notes; `kind` shows only one of the two."""
    items, total = invoices.list_invoices(
        access.session,
        kind=kind,
        invoice_status=invoice_status,
        customer_id=customer_id,
        limit=limit,
        offset=offset,
    )
    return InvoicePageOut(items=items, total=total)


@router.post("/invoices", response_model=InvoiceOut, status_code=status.HTTP_201_CREATED)
def create_invoice(body: InvoiceCreateIn, access: ClerkAccess, info: RequestInfoDep) -> InvoiceOut:
    """Creates a draft invoice or credit note, or with `post: true` a posted one."""
    if body.post:
        _require_accountant(access)
    actor = _actor(access, info)
    invoice = invoices.create_draft(access.session, actor, body)
    if body.post:
        invoices.post_invoice(access.session, actor, invoice)
    access.session.commit()
    return invoices.to_invoice_out(access.session, invoice)


@router.get("/invoices/{invoice_id}", response_model=InvoiceOut)
def get_invoice(invoice_id: int, access: TenantAccessDep) -> InvoiceOut:
    return invoices.to_invoice_out(access.session, invoices.get_invoice(access.session, invoice_id))


@router.put("/invoices/{invoice_id}", response_model=InvoiceOut)
def update_invoice(
    invoice_id: int, body: InvoiceIn, access: ClerkAccess, info: RequestInfoDep
) -> InvoiceOut:
    """Replaces a draft. Posted invoices cannot be changed."""
    invoice = invoices.get_invoice(access.session, invoice_id, lock=True)
    invoices.update_draft(access.session, _actor(access, info), invoice, body)
    access.session.commit()
    return invoices.to_invoice_out(access.session, invoice)


@router.delete("/invoices/{invoice_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_invoice(invoice_id: int, access: ClerkAccess) -> None:
    """Deletes a draft. Posted invoices cannot be deleted."""
    invoice = invoices.get_invoice(access.session, invoice_id, lock=True)
    invoices.delete_draft(access.session, invoice)
    access.session.commit()


@router.post("/invoices/{invoice_id}/post", response_model=InvoiceOut)
def post_invoice(invoice_id: int, access: AccountantAccess, info: RequestInfoDep) -> InvoiceOut:
    invoice = invoices.get_invoice(access.session, invoice_id, lock=True)
    invoices.post_invoice(access.session, _actor(access, info), invoice)
    access.session.commit()
    return invoices.to_invoice_out(access.session, invoice)


@router.post("/invoices/{invoice_id}/void", response_model=InvoiceOut)
def void_invoice(
    invoice_id: int, body: VoidIn, access: AccountantAccess, info: RequestInfoDep
) -> InvoiceOut:
    """Cancels a posted, unpaid invoice by reversing its journal entry."""
    invoice = invoices.get_invoice(access.session, invoice_id, lock=True)
    invoices.void_invoice(access.session, _actor(access, info), invoice, body.entry_date)
    access.session.commit()
    return invoices.to_invoice_out(access.session, invoice)


@router.get("/invoices/{invoice_id}/pdf", response_class=Response)
def get_invoice_pdf(invoice_id: int, access: TenantAccessDep, info: RequestInfoDep) -> Response:
    """The invoice or credit note as a PDF file."""
    invoice = invoices.get_invoice(access.session, invoice_id)
    filename, content = invoices.render_pdf(access.session, _actor(access, info), invoice)
    return Response(
        content,
        media_type="application/pdf",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/invoices/{invoice_id}/ubl", response_class=Response)
def get_invoice_ubl(invoice_id: int, access: TenantAccessDep) -> Response:
    """The posted invoice or credit note as an electronic invoice: UBL 2.1 XML."""
    check_feature(access.session, access.tenant, "e_invoicing")
    invoice = invoices.get_invoice(access.session, invoice_id)
    filename, content = invoices.render_ubl(access.session, invoice)
    return Response(
        content,
        media_type="application/xml",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.post("/invoices/{invoice_id}/send", response_model=SendOut)
def send_invoice(
    invoice_id: int, body: SendIn, access: ClerkAccess, info: RequestInfoDep
) -> SendOut:
    """Emails a posted invoice or credit note, as a PDF, to the customer."""
    invoice = invoices.get_invoice(access.session, invoice_id, lock=True)
    email = invoices.prepare_email(
        access.session, _actor(access, info), invoice, body.to, body.message
    )
    access.session.commit()
    try:
        mail.send(email)
    except Exception as exc:
        raise HTTPException(
            status.HTTP_502_BAD_GATEWAY, "The email could not be queued for sending. Try again."
        ) from exc
    return SendOut(
        to=email.to,
        delivery_configured=app_settings().mail_backend != "log",
        invoice=invoices.to_invoice_out(access.session, invoice),
    )


def _wanted(body: ApplyIn) -> dict[int, Decimal]:
    return {allocation.invoice_id: allocation.amount for allocation in body.allocations}


@router.post("/invoices/{invoice_id}/apply", response_model=InvoiceOut)
def apply_credit_note(
    invoice_id: int, body: ApplyIn, access: AccountantAccess, info: RequestInfoDep
) -> InvoiceOut:
    """Puts a posted credit note against the customer's invoices."""
    credit_note = invoices.get_invoice(access.session, invoice_id, lock=True)
    invoices.apply_credit(
        access.session, _actor(access, info), credit_note, _wanted(body), utcnow().date()
    )
    access.session.commit()
    return invoices.to_invoice_out(access.session, credit_note)


@router.post("/invoices/{invoice_id}/unapply", response_model=InvoiceOut)
def unapply_credit_note(
    invoice_id: int, body: UnapplyIn, access: AccountantAccess, info: RequestInfoDep
) -> InvoiceOut:
    """Takes a credit note off one invoice."""
    credit_note = invoices.get_invoice(access.session, invoice_id, lock=True)
    invoices.unapply_credit(access.session, _actor(access, info), credit_note, body.invoice_id)
    access.session.commit()
    return invoices.to_invoice_out(access.session, credit_note)


# --- Payments received ---------------------------------------------------------------


@router.get("/payments", response_model=PaymentPageOut)
def list_payments(
    access: TenantAccessDep, customer_id: int | None = None, limit: Limit = 50, offset: Offset = 0
) -> PaymentPageOut:
    items, total = payments.list_payments(
        access.session, customer_id=customer_id, limit=limit, offset=offset
    )
    return PaymentPageOut(items=items, total=total)


@router.post("/payments", response_model=PaymentOut, status_code=status.HTTP_201_CREATED)
def record_payment(
    body: PaymentIn,
    access: AccountantAccess,
    info: RequestInfoDep,
    response: Response,
    idempotency_key: Annotated[str | None, Header(min_length=1, max_length=100)] = None,
) -> PaymentOut:
    """Records a payment and posts it to the ledger.

    Send an `Idempotency-Key` header to make a retry safe: a second request with the same
    key returns the payment the first one recorded (status 200) instead of another.
    """
    session = access.session
    body_hash = payments.request_hash(body)

    def replay() -> PaymentOut | None:
        if idempotency_key is None:
            return None
        existing = payments.find_by_idempotency_key(session, idempotency_key)
        if existing is None:
            return None
        if existing.idempotency_hash != body_hash:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "This Idempotency-Key was already used for a different request",
            )
        response.status_code = status.HTTP_200_OK
        return payments.to_payment_out(session, existing)

    if (earlier := replay()) is not None:
        return earlier
    try:
        payment = payments.record_payment(
            session,
            _actor(access, info),
            body,
            idempotency_key=idempotency_key,
            idempotency_hash=body_hash,
        )
        session.commit()
    except IntegrityError:
        # Two requests with the same key arrived together and the other one won.
        session.rollback()
        if (earlier := replay()) is not None:
            return earlier
        raise
    return payments.to_payment_out(session, payment)


@router.get("/payments/{payment_id}", response_model=PaymentOut)
def get_payment(payment_id: int, access: TenantAccessDep) -> PaymentOut:
    return payments.to_payment_out(access.session, payments.get_payment(access.session, payment_id))


@router.post("/payments/{payment_id}/apply", response_model=PaymentOut)
def apply_payment(
    payment_id: int, body: ApplyIn, access: AccountantAccess, info: RequestInfoDep
) -> PaymentOut:
    """Puts money left on a payment against the customer's invoices."""
    payment = payments.get_payment(access.session, payment_id, lock=True)
    payments.apply_payment(
        access.session, _actor(access, info), payment, _wanted(body), utcnow().date()
    )
    access.session.commit()
    return payments.to_payment_out(access.session, payment)


@router.post("/payments/{payment_id}/unapply", response_model=PaymentOut)
def unapply_payment(
    payment_id: int, body: UnapplyIn, access: AccountantAccess, info: RequestInfoDep
) -> PaymentOut:
    """Takes a payment off one invoice; the money stays on the customer's account."""
    payment = payments.get_payment(access.session, payment_id, lock=True)
    payments.unapply_payment(access.session, _actor(access, info), payment, body.invoice_id)
    access.session.commit()
    return payments.to_payment_out(access.session, payment)


@router.post("/payments/{payment_id}/void", response_model=PaymentOut)
def void_payment(
    payment_id: int, body: VoidIn, access: AccountantAccess, info: RequestInfoDep
) -> PaymentOut:
    """Cancels a payment by reversing its journal entry."""
    payment = payments.get_payment(access.session, payment_id, lock=True)
    payments.void_payment(access.session, _actor(access, info), payment, body.entry_date)
    access.session.commit()
    return payments.to_payment_out(access.session, payment)


# --- Reports -------------------------------------------------------------------------


@router.get("/aged-receivables", response_model=AgedReceivablesOut)
def get_aged_receivables(access: TenantAccessDep, as_of: date | None = None) -> AgedReceivablesOut:
    """What customers owe on `as_of` (today if left out), by how overdue it is."""
    return reports.aged_receivables(access.session, as_of or utcnow().date())
