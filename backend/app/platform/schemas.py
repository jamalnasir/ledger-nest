from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator

from app.platform.models import FEATURES

Limit = Annotated[int, Field(ge=0, le=1_000_000)]
Status = Literal["active", "trialing", "past_due", "cancelled"]


def _known_features(value: list[str]) -> list[str]:
    unknown = [name for name in value if name not in FEATURES]
    if unknown:
        raise ValueError(f"Unknown feature: {unknown[0]}")
    return sorted(set(value))


class PlanIn(BaseModel):
    code: Annotated[str, StringConstraints(pattern=r"^[a-z0-9_-]{1,40}$")]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=100)]
    description: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = (
        None
    )
    price_note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=100)] | None = (
        None
    )
    # Left out: no limit.
    max_companies: Limit | None = None
    max_members: Limit | None = None
    max_documents_per_month: Limit | None = None
    max_ai_calls_per_month: Limit | None = None
    features: list[str] = []
    trial_days: Annotated[int, Field(ge=0, le=365)] = 0
    is_default: bool = False
    is_active: bool = True

    _features = field_validator("features")(_known_features)


class PlanOut(BaseModel):
    id: int
    code: str
    name: str
    description: str | None
    price_note: str | None
    max_companies: int | None
    max_members: int | None
    max_documents_per_month: int | None
    max_ai_calls_per_month: int | None
    features: list[str]
    trial_days: int
    is_default: bool
    is_active: bool
    # Organisations on this plan.
    organisations: int = 0


class UsageOut(BaseModel):
    companies: int
    members: int
    documents_this_month: int
    ai_calls_this_month: int


class SubscriptionOut(BaseModel):
    """An organisation's plan as its own members see it."""

    plan: PlanOut
    status: Status
    trial_ends_at: datetime | None
    # Nothing can be changed until the plan is put right.
    read_only: bool
    features: list[str]
    usage: UsageOut


class PlatformOrganisationOut(BaseModel):
    id: int
    name: str
    slug: str
    is_active: bool
    plan_code: str
    plan_name: str
    status: Status
    trial_ends_at: datetime | None
    read_only: bool
    # Features switched on or off for this organisation alone.
    feature_overrides: dict[str, bool]
    owner_emails: list[str]
    created_at: datetime
    usage: UsageOut


class PlatformOrganisationPageOut(BaseModel):
    items: list[PlatformOrganisationOut]
    total: int


class PlatformOrganisationIn(BaseModel):
    # Every field is optional: what is left out stays as it is.
    plan_code: str | None = None
    status: Status | None = None
    # With `clear_trial`, the trial's end is removed.
    trial_ends_at: datetime | None = None
    clear_trial: bool = False
    # False suspends the organisation: nobody can enter it.
    is_active: bool | None = None
    feature_overrides: dict[str, bool] | None = None

    @field_validator("feature_overrides")
    @classmethod
    def _known(cls, value: dict[str, bool] | None) -> dict[str, bool] | None:
        if value is not None:
            _known_features(list(value))
        return value


class PlatformSummaryOut(BaseModel):
    organisations: int
    active: int
    trialing: int
    suspended: int
    users: int
    features: dict[str, str]
