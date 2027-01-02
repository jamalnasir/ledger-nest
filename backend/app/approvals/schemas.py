from datetime import datetime
from decimal import Decimal
from typing import Annotated

from pydantic import BaseModel, Field, StringConstraints, field_validator

from app.approvals.models import KINDS, RequestStatus
from app.ledger.schemas import MoneyOut
from app.tenancy.models import Role

Note = Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)]


class RuleIn(BaseModel):
    kind: str
    min_amount: Annotated[Decimal, Field(ge=0, max_digits=19, decimal_places=4)] = Decimal(0)
    approver_role: Role = Role.ADMIN
    is_active: bool = True

    @field_validator("kind")
    @classmethod
    def _known_kind(cls, value: str) -> str:
        if value not in KINDS:
            raise ValueError(f"Unknown kind of document: {value}")
        return value

    @field_validator("approver_role")
    @classmethod
    def _can_post(cls, value: Role) -> Role:
        if not value.at_least(Role.ACCOUNTANT):
            raise ValueError("An approver must be an accountant, an admin or an owner")
        return value


class RuleOut(BaseModel):
    kind: str
    label: str
    min_amount: MoneyOut
    approver_role: Role
    is_active: bool
    # False for a kind that has no rule yet.
    exists: bool


class RequestIn(BaseModel):
    kind: str
    document_id: int
    note: Note | None = None


class DecisionIn(BaseModel):
    note: Note | None = None


class RequestOut(BaseModel):
    id: int
    kind: str
    label: str
    document_id: int
    amount: MoneyOut
    summary: str
    status: RequestStatus
    note: str | None
    requested_by: str | None
    requested_at: datetime
    decided_by: str | None
    decided_at: datetime | None
    decision_note: str | None
    # Whether the person asking may approve or reject it.
    can_decide: bool


class ApprovalStatusOut(BaseModel):
    # A rule covers this document at what it comes to now.
    required: bool
    approver_role: Role | None
    # The latest request for it, if any. It counts only for the amount it was made for.
    request: RequestOut | None
    # The document can be posted as far as approval goes.
    approved: bool
