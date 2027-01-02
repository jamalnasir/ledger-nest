from datetime import datetime
from decimal import Decimal
from typing import Annotated, Any

from pydantic import BaseModel, EmailStr, Field, StringConstraints, field_validator

from app.tenancy.models import MODULES, Level, Role

CurrencyCode = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
OrganisationName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]


Optional50 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=50)]
Optional100 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)]
Optional255 = Annotated[str, StringConstraints(strip_whitespace=True, max_length=255)]


class CompanyOut(BaseModel):
    id: int
    name: str
    legal_name: str | None
    base_currency: str
    tax_number: str | None
    tax_name: str | None = None
    tax_number_label: str | None = None
    address: str | None
    city: str | None
    country: str | None
    phone: str | None
    email: str | None
    website: str | None
    is_active: bool
    require_second_person: bool
    ai_enabled: bool = False
    # Prefix and digits of each kind of document's numbers, for showing them.
    number_formats: dict[str, dict[str, Any]] = {}

    @field_validator("number_formats", mode="before")
    @classmethod
    def _none_is_empty(cls, value: object) -> object:
        return value or {}


class CompanyIn(BaseModel):
    name: OrganisationName
    legal_name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=200)] | None = (
        None
    )
    base_currency: CurrencyCode = "USD"
    tax_number: Optional50 | None = None
    # What the tax and its registration number are called where the company is.
    tax_name: Annotated[str, StringConstraints(strip_whitespace=True, max_length=30)] | None = None
    tax_number_label: Optional50 | None = None
    address: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = None
    city: Optional100 | None = None
    country: Annotated[str, StringConstraints(pattern=r"^[A-Z]{2}$")] | None = None
    phone: Optional50 | None = None
    email: EmailStr | None = None
    website: Optional255 | None = None
    is_active: bool = True
    # The person who prepared a document cannot be the one who posts it.
    require_second_person: bool = False
    # Allows AI features, which send what they read to the server's AI provider.
    ai_enabled: bool = False


class OrganisationOut(BaseModel):
    id: int
    name: str
    slug: str
    # The currency a new company starts with.
    base_currency: str
    role: Role
    # The member's custom role, if they have one.
    custom_role_name: str | None = None
    # What the member may do in each module: none, view, draft, post or admin.
    permissions: dict[str, str] = {}
    # The largest amount the member may post in one document; None means no limit.
    post_limit: Decimal | None = None
    # The companies the member may work in that are in use, the first one made first.
    companies: list[CompanyOut] = []


class OrganisationCreateIn(BaseModel):
    name: OrganisationName
    base_currency: CurrencyCode = "USD"


class OrganisationUpdateIn(BaseModel):
    name: OrganisationName


class MemberOut(BaseModel):
    id: int
    user_id: int
    email: str
    full_name: str
    role: Role
    custom_role_id: int | None = None
    custom_role_name: str | None = None
    # The companies the member is limited to. Empty: every company.
    company_ids: list[int] = []
    joined_at: datetime


class RoleIn(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    # A level for each module: none, view, draft, post or admin. Left out means none.
    permissions: dict[str, str]
    post_limit: Annotated[Decimal, Field(ge=0, max_digits=19, decimal_places=4)] | None = None

    @field_validator("permissions")
    @classmethod
    def _known_modules_and_levels(cls, value: dict[str, str]) -> dict[str, str]:
        for module, level in value.items():
            if module not in MODULES:
                raise ValueError(f"Unknown module: {module}")
            if level.upper() not in Level.__members__:
                raise ValueError(f"Unknown level: {level}")
        return {module: value.get(module, "none").lower() for module in MODULES}


class RoleOut(BaseModel):
    id: int
    name: str
    permissions: dict[str, str]
    post_limit: Decimal | None
    members: int


class MemberAddIn(BaseModel):
    email: EmailStr
    role: Role


class MemberUpdateIn(BaseModel):
    # One of the two: a built-in role, or a custom role of the organisation.
    role: Role | None = None
    custom_role_id: int | None = None
    # The companies to limit the member to. Left out: no change. Empty: every company.
    company_ids: list[int] | None = None


class InvitationIn(BaseModel):
    email: EmailStr
    role: Role


class InvitationOut(BaseModel):
    id: int
    email: str
    role: Role
    expires_at: datetime
    created_at: datetime


class InvitationCreatedOut(InvitationOut):
    # The link that was emailed. Shown once, so it can also be passed on by hand when
    # the server does not send email.
    accept_url: str
    # False when the server only writes emails to its log (MAIL_BACKEND=log).
    delivery_configured: bool


class InvitationInfoOut(BaseModel):
    """What the holder of an invitation link is shown before accepting."""

    organisation_name: str
    email: str
    role: Role
    # Whether the invited address already has an account: sign in, or create one.
    account_exists: bool


class InvitationAcceptIn(BaseModel):
    token: str


class AuditEntryOut(BaseModel):
    id: int
    action: str
    actor_email: str | None
    entity_type: str | None
    entity_id: str | None
    changes: dict[str, Any] | None
    ip_address: str | None
    created_at: datetime


class AuditPageOut(BaseModel):
    items: list[AuditEntryOut]
    # Pass as `before_id` to get the next (older) page; null when there are no more entries.
    next_before_id: int | None
