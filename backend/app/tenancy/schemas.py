from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, EmailStr, StringConstraints

from app.tenancy.models import Role

CurrencyCode = Annotated[str, StringConstraints(pattern=r"^[A-Z]{3}$")]
OrganisationName = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)
]


class OrganisationOut(BaseModel):
    id: int
    name: str
    slug: str
    base_currency: str
    role: Role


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
    joined_at: datetime


class MemberAddIn(BaseModel):
    email: EmailStr
    role: Role


class MemberUpdateIn(BaseModel):
    role: Role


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
