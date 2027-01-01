from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Header, HTTPException, Query, Response, status
from sqlalchemy.exc import IntegrityError

from app.audit.service import RequestInfo, RequestInfoDep
from app.core.db import utcnow
from app.ledger.common import Actor
from app.sales import customers, invoices, payments, reports, settings
from app.sales.models import InvoiceStatus
from app.sales.schemas import (
    AgedReceivablesOut,
    CustomerIn,
    CustomerOut,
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
    TaxRateIn,
    TaxRateOut,
    VoidIn,
)
from app.tenancy.deps import AccountantAccess, ClerkAccess, TenantAccess, TenantAccessDep
from app.tenancy.models import Role

router = APIRouter(prefix="/sales", tags=["sales"])

Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0)]


def _actor(access: TenantAccess, info: RequestInfo) -> Actor:
    return Actor(tenant_id=access.tenant.id, user_id=access.user.id, info=info)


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


# --- Tax rates and settings ----------------------------------------------------------


@router.get("/tax-rates", response_model=list[TaxRateOut])
def list_tax_rates(access: TenantAccessDep) -> list[TaxRateOut]:
    return [settings.to_tax_rate_out(r) for r in settings.list_tax_rates(access.session)]


@router.post("/tax-rates", response_model=TaxRateOut, status_code=status.HTTP_201_CREATED)
def create_tax_rate(body: TaxRateIn, access: AccountantAccess, info: RequestInfoDep) -> TaxRateOut:
    rate = settings.create_tax_rate(access.session, _actor(access, info), body)
    access.session.commit()
    return settings.to_tax_rate_out(rate)


@router.put("/tax-rates/{rate_id}", response_model=TaxRateOut)
def update_tax_rate(
    rate_id: int, body: TaxRateIn, access: AccountantAccess, info: RequestInfoDep
) -> TaxRateOut:
    rate = settings.get_tax_rate(access.session, rate_id, lock=True)
    settings.update_tax_rate(access.session, _actor(access, info), rate, body)
    access.session.commit()
    return settings.to_tax_rate_out(rate)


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
    if not access.role.at_least(Role.ACCOUNTANT):
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "Posting needs the accountant role or higher"
        )


@router.get("/invoices", response_model=InvoicePageOut)
def list_invoices(
    access: TenantAccessDep,
    invoice_status: Annotated[InvoiceStatus | None, Query(alias="status")] = None,
    customer_id: int | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> InvoicePageOut:
    items, total = invoices.list_invoices(
        access.session,
        invoice_status=invoice_status,
        customer_id=customer_id,
        limit=limit,
        offset=offset,
    )
    return InvoicePageOut(items=items, total=total)


@router.post("/invoices", response_model=InvoiceOut, status_code=status.HTTP_201_CREATED)
def create_invoice(body: InvoiceCreateIn, access: ClerkAccess, info: RequestInfoDep) -> InvoiceOut:
    """Creates a draft invoice, or with `post: true` a posted one."""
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
