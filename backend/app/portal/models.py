"""Portals for customers and vendors, and payments taken online.

A portal is a page a customer or vendor opens with a secret link, without an account:
it shows their own documents and nothing else. A customer can pay an invoice there if
the company has connected a payment provider.
"""

import enum
from datetime import datetime

from sqlalchemy import ForeignKey, ForeignKeyConstraint, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import (
    Base,
    BigId,
    IdMixin,
    Money,
    TimestampMixin,
    UtcDateTime,
    str_enum,
    utcnow_seconds,
)
from app.tenancy.scoping import CompanyScoped, company_table_args


def _key(column: str, table: str) -> ForeignKeyConstraint:
    return ForeignKeyConstraint(
        ["tenant_id", column], [f"{table}.tenant_id", f"{table}.id"], ondelete="RESTRICT"
    )


class PartyKind(enum.StrEnum):
    CUSTOMER = "customer"
    VENDOR = "vendor"


class PortalLink(IdMixin, CompanyScoped, Base):
    """A secret address that opens one customer's or vendor's portal.

    Only a hash of the secret is kept, so the address cannot be read back from here.
    """

    __tablename__ = "portal_links"
    __table_args__ = company_table_args(
        Index("ix_portal_links_token_hash", "token_hash", unique=True),
        Index("ix_portal_links_tenant_id_party", "tenant_id", "party_kind", "party_id"),
    )

    party_kind: Mapped[PartyKind] = mapped_column(str_enum(PartyKind))
    party_id: Mapped[int] = mapped_column(BigId)
    token_hash: Mapped[str] = mapped_column(String(64))
    created_by_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("users.id"))
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow_seconds)
    expires_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    last_used_at: Mapped[datetime | None] = mapped_column(UtcDateTime)


class GatewaySettings(IdMixin, CompanyScoped, TimestampMixin, Base):
    """One row per company: the payment provider customers pay through."""

    __tablename__ = "gateway_settings"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "company_id"), _key("deposit_account_id", "accounts")
    )

    provider: Mapped[str] = mapped_column(String(30))
    is_enabled: Mapped[bool] = mapped_column(default=False)
    # Both are kept encrypted. The second checks that a notification is the provider's.
    secret_key: Mapped[str | None] = mapped_column(String(1000))
    webhook_secret: Mapped[str | None] = mapped_column(String(1000))
    # The account money paid online is recorded in until the provider pays it out.
    deposit_account_id: Mapped[int | None] = mapped_column(BigId)


class OnlinePaymentStatus(enum.StrEnum):
    PENDING = "pending"  # the customer was sent to the provider's page
    PAID = "paid"


class OnlinePayment(IdMixin, CompanyScoped, Base):
    """One attempt to pay an invoice through the provider."""

    __tablename__ = "online_payments"
    __table_args__ = company_table_args(
        UniqueConstraint("tenant_id", "provider", "provider_ref"), _key("invoice_id", "invoices")
    )

    invoice_id: Mapped[int] = mapped_column(BigId)
    amount: Mapped[Money]
    currency: Mapped[str] = mapped_column(String(3))
    provider: Mapped[str] = mapped_column(String(30))
    # The provider's own id for the payment page.
    provider_ref: Mapped[str] = mapped_column(String(200))
    status: Mapped[OnlinePaymentStatus] = mapped_column(
        str_enum(OnlinePaymentStatus), default=OnlinePaymentStatus.PENDING
    )
    # The payment recorded in the books once the provider confirmed it.
    customer_payment_id: Mapped[int | None] = mapped_column(BigId)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow_seconds)
    paid_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
