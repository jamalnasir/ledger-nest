"""Portal links, what a portal shows, and taking payment online."""

import hashlib
import secrets
from collections.abc import Mapping
from datetime import timedelta
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core import mail
from app.core.config import get_settings
from app.core.db import utcnow, utcnow_seconds
from app.core.secrets import decrypt, encrypt
from app.ledger.accounts import has_children
from app.ledger.common import Actor, audit
from app.ledger.models import Account, AccountType
from app.portal.models import (
    GatewaySettings,
    OnlinePayment,
    OnlinePaymentStatus,
    PartyKind,
    PortalLink,
)
from app.portal.providers import PROVIDER_LABELS, PROVIDERS, ProviderError
from app.portal.schemas import (
    GatewaySettingsIn,
    GatewaySettingsOut,
    LinkIn,
    LinkOut,
    PortalDocumentOut,
    PortalOut,
)
from app.purchases import bills
from app.purchases.models import Bill, BillKind, BillStatus, Vendor
from app.sales import invoices, payments
from app.sales.models import Customer, Invoice, InvoiceKind, InvoiceStatus
from app.sales.schemas import AllocationIn, PaymentIn
from app.tenancy.companies import active_company
from app.tenancy.context import bind_tenant, require_company_id
from app.tenancy.scoping import SKIP_TENANT_FILTER

ZERO = Decimal(0)
SECRET_PURPOSE = "payment-gateway"  # noqa: S105 (a label for key derivation, not a secret)


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


# --- Links ---------------------------------------------------------------------------


def _party_name(session: Session, kind: PartyKind, party_id: int) -> str | None:
    model = Customer if kind is PartyKind.CUSTOMER else Vendor
    return session.scalar(select(model.name).where(model.id == party_id))


def links_out(session: Session, links: list[PortalLink]) -> list[LinkOut]:
    return [
        LinkOut(
            id=link.id,
            party_kind=link.party_kind,
            party_id=link.party_id,
            party_name=_party_name(session, link.party_kind, link.party_id) or "",
            created_at=link.created_at,
            expires_at=link.expires_at,
            last_used_at=link.last_used_at,
        )
        for link in links
    ]


def list_links(session: Session) -> list[LinkOut]:
    links = session.scalars(
        select(PortalLink).where(PortalLink.revoked_at.is_(None)).order_by(PortalLink.id.desc())
    )
    return links_out(session, list(links))


def create_link(session: Session, actor: Actor, body: LinkIn) -> tuple[PortalLink, str]:
    """Makes a portal link and returns it with its address, which is not kept."""
    name = _party_name(session, body.party_kind, body.party_id)
    if name is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"That {body.party_kind.value} was not found"
        )
    token = secrets.token_urlsafe(32)
    link = PortalLink(
        party_kind=body.party_kind,
        party_id=body.party_id,
        token_hash=_hash(token),
        created_by_id=actor.user_id,
        expires_at=(
            None
            if body.expires_in_days is None
            else utcnow_seconds() + timedelta(days=body.expires_in_days)
        ),
    )
    session.add(link)
    session.flush()
    audit(
        session,
        actor,
        "portal_link.created",
        "portal_link",
        link.id,
        {"party": body.party_kind.value, "name": name},
    )
    return link, mail.link(f"/portal/{token}")


def revoke_link(session: Session, actor: Actor, link_id: int) -> None:
    link = session.scalar(select(PortalLink).where(PortalLink.id == link_id).with_for_update())
    if link is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Link not found")
    link.revoked_at = utcnow_seconds()
    session.flush()
    audit(session, actor, "portal_link.revoked", "portal_link", link.id, None)


def open_link(session: Session, token: str) -> PortalLink:
    """Finds the link a visitor holds and points the session at its company.

    The same answer is given for a link that never existed, has run out or was revoked.
    """
    link = session.scalar(
        select(PortalLink)
        .where(PortalLink.token_hash == _hash(token))
        .execution_options(**{SKIP_TENANT_FILTER: True})
    )
    if (
        link is None
        or link.revoked_at is not None
        or (link.expires_at is not None and link.expires_at < utcnow_seconds())
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "This link does not work any more")
    bind_tenant(session, link.tenant_id, link.company_id)
    link.last_used_at = utcnow_seconds()
    return link


# --- What a portal shows -------------------------------------------------------------


def portal_view(session: Session, link: PortalLink) -> PortalOut:
    company = active_company(session)
    documents: list[PortalDocumentOut] = []
    if link.party_kind is PartyKind.CUSTOMER:
        rows = list(
            session.scalars(
                select(Invoice)
                .where(Invoice.customer_id == link.party_id, Invoice.status == InvoiceStatus.POSTED)
                .order_by(Invoice.invoice_date.desc(), Invoice.id.desc())
                .limit(200)
            )
        )
        for summary, invoice in zip(invoices.to_summaries(session, rows), rows, strict=True):
            is_invoice = invoice.kind is InvoiceKind.INVOICE
            documents.append(
                PortalDocumentOut(
                    id=invoice.id,
                    kind=invoice.kind.value,
                    number=invoices.invoice_label(invoice),
                    document_date=invoice.invoice_date,
                    due_date=invoice.due_date,
                    currency=invoice.currency or company.base_currency,
                    total=invoice.total,
                    balance=summary.balance if is_invoice else ZERO,
                    reference=invoice.reference,
                )
            )
    else:
        bill_rows = list(
            session.scalars(
                select(Bill)
                .where(Bill.vendor_id == link.party_id, Bill.status == BillStatus.POSTED)
                .order_by(Bill.bill_date.desc(), Bill.id.desc())
                .limit(200)
            )
        )
        for bill_summary, bill in zip(
            bills.to_summaries(session, bill_rows), bill_rows, strict=True
        ):
            documents.append(
                PortalDocumentOut(
                    id=bill.id,
                    kind=bill.kind.value,
                    number=bills.bill_label(bill),
                    document_date=bill.bill_date,
                    due_date=bill.due_date,
                    currency=bill.currency or company.base_currency,
                    total=bill.total,
                    balance=bill_summary.balance if bill.kind is BillKind.BILL else ZERO,
                    # What the vendor knows the bill by: its own invoice number.
                    reference=bill.reference,
                )
            )
    gateway = _settings(session)
    return PortalOut(
        party_kind=link.party_kind,
        party_name=_party_name(session, link.party_kind, link.party_id) or "",
        company_name=company.legal_name or company.name,
        documents=documents,
        can_pay=link.party_kind is PartyKind.CUSTOMER and _ready(gateway),
    )


def portal_invoice(session: Session, link: PortalLink, invoice_id: int) -> Invoice:
    """One of the customer's own posted invoices; anything else is not found."""
    invoice = session.scalar(select(Invoice).where(Invoice.id == invoice_id))
    if (
        link.party_kind is not PartyKind.CUSTOMER
        or invoice is None
        or invoice.customer_id != link.party_id
        or invoice.status is not InvoiceStatus.POSTED
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invoice not found")
    return invoice


# --- The payment provider ------------------------------------------------------------


def _settings(session: Session) -> GatewaySettings | None:
    return session.scalar(select(GatewaySettings))


def _test_provider_allowed() -> bool:
    settings = get_settings()
    return settings.environment != "production" or settings.payment_test_provider


def _ready(gateway: GatewaySettings | None) -> bool:
    return (
        gateway is not None
        and gateway.is_enabled
        and gateway.provider in PROVIDERS
        and (gateway.provider != "fake" or _test_provider_allowed())
        and gateway.deposit_account_id is not None
        and (gateway.provider == "fake" or gateway.secret_key is not None)
    )


def settings_out(session: Session) -> GatewaySettingsOut:
    gateway = _settings(session)
    allowed = dict(PROVIDER_LABELS)
    if not _test_provider_allowed():
        allowed.pop("fake")
    return GatewaySettingsOut(
        provider=None if gateway is None else gateway.provider,
        is_enabled=gateway is not None and gateway.is_enabled,
        deposit_account_id=None if gateway is None else gateway.deposit_account_id,
        has_secret_key=gateway is not None and gateway.secret_key is not None,
        has_webhook_secret=gateway is not None and gateway.webhook_secret is not None,
        webhook_url=mail.link(f"/api/v1/gateway/webhooks/{require_company_id(session)}"),
        providers=allowed,
    )


def save_settings(session: Session, actor: Actor, body: GatewaySettingsIn) -> GatewaySettingsOut:
    if body.provider not in PROVIDERS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown payment provider")
    if body.provider == "fake" and not _test_provider_allowed():
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "The test provider is not offered in production"
        )
    if body.deposit_account_id is not None:
        account = session.scalar(select(Account).where(Account.id == body.deposit_account_id))
        if account is None or account.type is not AccountType.ASSET:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "Money paid online goes into an asset account, such as a bank account",
            )
        if not account.is_active or has_children(session, account.id):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "Choose an active account with no accounts under it",
            )
    gateway = session.scalar(select(GatewaySettings).with_for_update())
    if gateway is None:
        gateway = GatewaySettings(provider=body.provider)
        session.add(gateway)
    if gateway.provider != body.provider:
        # Keys belong to one provider: another provider starts without them.
        gateway.secret_key = gateway.webhook_secret = None
    gateway.provider = body.provider
    gateway.deposit_account_id = body.deposit_account_id
    if body.secret_key:
        gateway.secret_key = encrypt(body.secret_key, SECRET_PURPOSE)
    if body.webhook_secret:
        gateway.webhook_secret = encrypt(body.webhook_secret, SECRET_PURPOSE)
    gateway.is_enabled = body.is_enabled
    if body.is_enabled and not _ready(gateway):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "To switch online payment on, choose the account and enter the provider's key",
        )
    session.flush()
    audit(
        session,
        actor,
        "gateway.saved",
        "gateway_settings",
        gateway.id,
        {"provider": gateway.provider, "is_enabled": gateway.is_enabled},
    )
    return settings_out(session)


def start_checkout(session: Session, invoice: Invoice, return_url: str) -> str:
    """Opens a payment page for what is still owed on an invoice, and returns its address."""
    gateway = _settings(session)
    if gateway is None or not _ready(gateway):
        raise HTTPException(status.HTTP_409_CONFLICT, "Online payment is not switched on")
    if invoice.kind is not InvoiceKind.INVOICE:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only an invoice can be paid")
    owed = invoices.to_summaries(session, [invoice])[0].balance
    if owed <= 0:
        raise HTTPException(status.HTTP_409_CONFLICT, "This invoice is already paid")
    company = active_company(session)
    currency = invoice.currency or company.base_currency
    secret_key = decrypt(gateway.secret_key, SECRET_PURPOSE) if gateway.secret_key else ""
    try:
        checkout = PROVIDERS[gateway.provider].create_checkout(
            secret_key or "",
            amount=owed,
            currency=currency,
            description=f"Invoice {invoices.invoice_label(invoice)} from "
            f"{company.legal_name or company.name}",
            return_url=return_url,
            company_id=company.id,
        )
    except ProviderError as error:
        raise HTTPException(status.HTTP_502_BAD_GATEWAY, str(error)) from error
    session.add(
        OnlinePayment(
            invoice_id=invoice.id,
            amount=owed,
            currency=currency,
            provider=gateway.provider,
            provider_ref=checkout.reference,
        )
    )
    session.flush()
    return checkout.url


def bind_company(session: Session, company_id: int) -> GatewaySettings:
    """Points the session at the company a notification is for, by its gateway settings."""
    gateway = session.scalar(
        select(GatewaySettings)
        .where(GatewaySettings.company_id == company_id)
        .execution_options(**{SKIP_TENANT_FILTER: True})
    )
    if gateway is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    bind_tenant(session, gateway.tenant_id, gateway.company_id)
    return gateway


def complete(session: Session, gateway: GatewaySettings, reference: str) -> bool:
    """Records the payment the provider confirmed. A second notification changes nothing."""
    online = session.scalar(
        select(OnlinePayment)
        .where(OnlinePayment.provider == gateway.provider, OnlinePayment.provider_ref == reference)
        .with_for_update()
    )
    if online is None or online.status is not OnlinePaymentStatus.PENDING:
        return False
    if gateway.deposit_account_id is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Online payment has no account to go into")
    invoice = invoices.get_invoice(session, online.invoice_id, lock=True)
    owed = invoices.to_summaries(session, [invoice])[0].balance
    against = min(online.amount, max(owed, ZERO))
    actor = Actor(tenant_id=gateway.tenant_id, company_id=gateway.company_id)
    payment = payments.record_payment(
        session,
        actor,
        PaymentIn(
            customer_id=invoice.customer_id,
            payment_date=utcnow().date(),
            amount=online.amount,
            deposit_account_id=gateway.deposit_account_id,
            reference=f"Online {reference}"[:100],
            currency=invoice.currency,
            exchange_rate=invoice.exchange_rate,
            # Paid some other way in the meantime: the money stays as credit.
            allocations=[AllocationIn(invoice_id=invoice.id, amount=against)] if against else [],
        ),
    )
    online.status = OnlinePaymentStatus.PAID
    online.customer_payment_id = payment.id
    online.paid_at = utcnow_seconds()
    session.flush()
    return True


def handle_webhook(
    session: Session, company_id: int, headers: Mapping[str, str], body: bytes
) -> bool:
    """Checks a provider's notification is genuine and records the payment it reports."""
    gateway = bind_company(session, company_id)
    secret = decrypt(gateway.webhook_secret, SECRET_PURPOSE) if gateway.webhook_secret else None
    if not secret or gateway.provider not in PROVIDERS:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Notifications are not set up")
    try:
        event = PROVIDERS[gateway.provider].read_event(headers, body, secret)
    except (ProviderError, ValueError) as error:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "The notification was refused") from error
    if event is None or not event.paid:
        return False
    return complete(session, gateway, event.reference)
