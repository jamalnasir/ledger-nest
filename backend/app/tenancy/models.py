import enum
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import JSON, Enum, ForeignKey, Numeric, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, BigId, IdMixin, TimestampMixin, UtcDateTime, utcnow
from app.tenancy.scoping import TenantScoped, tenant_table_args


class Role(enum.StrEnum):
    """Roles, from most to least powerful. Each role can do everything the ones below it can."""

    OWNER = "owner"
    ADMIN = "admin"
    ACCOUNTANT = "accountant"
    CLERK = "clerk"
    VIEWER = "viewer"

    @property
    def rank(self) -> int:
        return _ROLE_RANK[self]

    def at_least(self, minimum: "Role") -> bool:
        return self.rank >= minimum.rank


_ROLE_RANK = {Role.VIEWER: 0, Role.CLERK: 1, Role.ACCOUNTANT: 2, Role.ADMIN: 3, Role.OWNER: 4}


class Level(enum.IntEnum):
    """What a member may do in one module. Each level includes the ones below it."""

    NONE = 0  # the module is hidden
    VIEW = 1  # read everything
    DRAFT = 2  # prepare drafts and records that post nothing
    POST = 3  # post to the ledger, void, take payments
    ADMIN = 4  # close periods and years, undo reconciliations


# The parts of the application a custom role sets a level for.
MODULES = ("ledger", "sales", "purchases", "inventory", "banking", "reports")

# The built-in roles have the same level in every module.
ROLE_LEVELS = {
    Role.VIEWER: Level.VIEW,
    Role.CLERK: Level.DRAFT,
    Role.ACCOUNTANT: Level.POST,
    Role.ADMIN: Level.ADMIN,
    Role.OWNER: Level.ADMIN,
}


class Tenant(IdMixin, TimestampMixin, Base):
    """An organisation. All business data belongs to exactly one tenant."""

    __tablename__ = "tenants"

    name: Mapped[str] = mapped_column(String(200))
    slug: Mapped[str] = mapped_column(String(63), unique=True)
    base_currency: Mapped[str] = mapped_column(String(3), default="USD")
    # False: suspended by whoever runs the service. Nobody can enter it.
    is_active: Mapped[bool] = mapped_column(default=True)
    # The plan it is on. Empty: the default plan.
    plan_id: Mapped[int | None] = mapped_column(BigId, ForeignKey("plans.id"))
    # active, trialing, past_due or cancelled. Nothing is charged from here: whoever
    # runs the service sets this.
    subscription_status: Mapped[str] = mapped_column(String(20), default="active")
    # While trialing: when the trial runs out and the organisation becomes read-only.
    trial_ends_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    # Features switched on or off for this organisation alone, over its plan.
    feature_overrides: Mapped[dict[str, Any] | None] = mapped_column(JSON)


class Membership(IdMixin, TimestampMixin, Base):
    """Links a user to a tenant with a role. A user may belong to several tenants.

    This is a platform table, not a `TenantScoped` one: it is read before a tenant
    context exists, to decide which tenants a user may enter.
    """

    __tablename__ = "memberships"
    __table_args__ = (UniqueConstraint("tenant_id", "user_id"),)

    tenant_id: Mapped[int] = mapped_column(BigId, ForeignKey("tenants.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(
        BigId, ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[Role] = mapped_column(
        Enum(Role, native_enum=False, length=20, values_callable=lambda e: [m.value for m in e])
    )
    # A role made by the organisation. It decides what the member may do in each module;
    # `role` is then viewer, so a custom role never carries administration rights.
    custom_role_id: Mapped[int | None] = mapped_column(
        BigId, ForeignKey("roles.id", ondelete="SET NULL")
    )


class CustomRole(IdMixin, TimestampMixin, Base):
    """A role an organisation defines: a level for each module, and a posting limit."""

    __tablename__ = "roles"
    __table_args__ = (UniqueConstraint("tenant_id", "name"),)

    tenant_id: Mapped[int] = mapped_column(BigId, ForeignKey("tenants.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(100))
    # Module name to level name, such as {"sales": "post", "ledger": "view"}.
    permissions: Mapped[dict[str, Any]] = mapped_column(JSON)
    # The largest amount a member with this role may post in one document. None: no limit.
    post_limit: Mapped[Decimal | None] = mapped_column(Numeric(19, 4))

    def level(self, module: str) -> Level:
        name = str(self.permissions.get(module, "none")).upper()
        return Level[name] if name in Level.__members__ else Level.NONE


class MembershipCompany(IdMixin, Base):
    """Limits a member to some of the organisation's companies. No rows: every company."""

    __tablename__ = "membership_companies"
    __table_args__ = (UniqueConstraint("membership_id", "company_id"),)

    membership_id: Mapped[int] = mapped_column(
        BigId, ForeignKey("memberships.id", ondelete="CASCADE")
    )
    company_id: Mapped[int] = mapped_column(BigId, ForeignKey("companies.id", ondelete="CASCADE"))


class Invitation(IdMixin, Base):
    """An invitation, sent by email, to join an organisation with a role.

    Like `Membership` this is a platform table: it is read before the invited person is a
    member, so no tenant context exists yet. Only a hash of the link's token is stored.
    """

    __tablename__ = "invitations"

    tenant_id: Mapped[int] = mapped_column(
        BigId, ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    email: Mapped[str] = mapped_column(String(320))
    role: Mapped[Role] = mapped_column(
        Enum(Role, native_enum=False, length=20, values_callable=lambda e: [m.value for m in e])
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    invited_by_id: Mapped[int | None] = mapped_column(
        BigId, ForeignKey("users.id", ondelete="SET NULL")
    )
    expires_at: Mapped[datetime] = mapped_column(UtcDateTime)
    accepted_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    revoked_at: Mapped[datetime | None] = mapped_column(UtcDateTime)
    created_at: Mapped[datetime] = mapped_column(UtcDateTime, default=utcnow)


class Company(IdMixin, TenantScoped, TimestampMixin, Base):
    """A company of an organisation: one legal entity with its own set of books.

    Every organisation has at least one. Accounts, entries, customers, invoices and the
    rest belong to a company, and a user works in one company at a time.
    """

    __tablename__ = "companies"
    __table_args__ = tenant_table_args(UniqueConstraint("tenant_id", "name"))

    name: Mapped[str] = mapped_column(String(200))
    # The registered name, printed on invoices when it differs from the everyday name.
    legal_name: Mapped[str | None] = mapped_column(String(200))
    # The currency the books are kept in. It cannot change once entries are posted.
    base_currency: Mapped[str] = mapped_column(String(3), default="USD")
    tax_number: Mapped[str | None] = mapped_column(String(50))
    # What the tax is called where the company is (VAT, GST, sales tax), and what its
    # registration number is called (TRN, VAT number, ABN). Empty: "Tax", "Tax number".
    tax_name: Mapped[str | None] = mapped_column(String(30))
    tax_number_label: Mapped[str | None] = mapped_column(String(50))
    address: Mapped[str | None] = mapped_column(String(500))
    city: Mapped[str | None] = mapped_column(String(100))
    # ISO 3166-1 alpha-2, such as AE.
    country: Mapped[str | None] = mapped_column(String(2))
    phone: Mapped[str | None] = mapped_column(String(50))
    email: Mapped[str | None] = mapped_column(String(255))
    website: Mapped[str | None] = mapped_column(String(255))
    is_active: Mapped[bool] = mapped_column(default=True)
    # When set, the person who prepared an invoice, a bill or a journal entry cannot be
    # the one who posts it.
    require_second_person: Mapped[bool] = mapped_column(default=False)
    # An admin's go-ahead for AI features, which send what they read to the AI provider
    # the server is set up with. Off until someone turns it on.
    ai_enabled: Mapped[bool] = mapped_column(default=False)
    # Prefix and digits of the numbers of each kind of document, where they differ from
    # the defaults: {"invoice": {"prefix": "INV", "padding": 4}}.
    number_formats: Mapped[dict[str, Any] | None] = mapped_column(JSON)
