from datetime import date, datetime
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints

from app.ledger.schemas import MoneyOut
from app.portal.models import PartyKind


class LinkIn(BaseModel):
    party_kind: PartyKind
    party_id: int
    # How long the link works. Left out: until it is revoked.
    expires_in_days: Annotated[int, Field(ge=1, le=3650)] | None = None


class LinkOut(BaseModel):
    id: int
    party_kind: PartyKind
    party_id: int
    party_name: str
    created_at: datetime
    expires_at: datetime | None
    last_used_at: datetime | None


class LinkCreatedOut(LinkOut):
    # The address to send. It is shown once: only a hash of it is kept.
    url: str


class PortalDocumentOut(BaseModel):
    id: int
    # invoice, credit_note, bill or vendor_credit.
    kind: str
    number: str
    document_date: date
    due_date: date
    currency: str
    total: MoneyOut
    # What is still to pay. Zero for a credit note or a vendor credit.
    balance: MoneyOut
    reference: str | None


class PortalOut(BaseModel):
    party_kind: PartyKind
    party_name: str
    company_name: str
    documents: list[PortalDocumentOut]
    # Invoices can be paid online from the portal.
    can_pay: bool


class CheckoutOut(BaseModel):
    url: str


class GatewaySettingsIn(BaseModel):
    provider: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=30)]
    is_enabled: bool = False
    deposit_account_id: int | None = None
    # Left out: the key already saved is kept.
    secret_key: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = (
        None
    )
    webhook_secret: (
        Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None
    ) = None


class GatewaySettingsOut(BaseModel):
    provider: str | None
    is_enabled: bool
    deposit_account_id: int | None
    # The keys themselves are never sent back.
    has_secret_key: bool
    has_webhook_secret: bool
    # Where the provider sends its notifications.
    webhook_url: str
    providers: dict[str, str]


class FakeCompleteIn(BaseModel):
    reference: Annotated[str, StringConstraints(min_length=1, max_length=200)]
