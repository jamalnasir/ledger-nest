from dataclasses import dataclass
from decimal import Decimal
from typing import Any

from sqlalchemy.orm import Session

from app.audit.service import RequestInfo, record_audit


@dataclass(frozen=True)
class Actor:
    """Who is making a change, and in which organisation."""

    tenant_id: int
    # The company being worked in; None means the tenant's first company.
    company_id: int | None = None
    user_id: int | None = None
    info: RequestInfo | None = None
    # The largest amount the person may post in one document; None means no limit.
    post_limit: Decimal | None = None


def audit(
    session: Session,
    actor: Actor,
    action: str,
    entity_type: str,
    entity_id: int,
    changes: dict[str, Any] | None = None,
) -> None:
    record_audit(
        session,
        action,
        info=actor.info,
        actor_user_id=actor.user_id,
        tenant_id=actor.tenant_id,
        entity_type=entity_type,
        entity_id=entity_id,
        changes=changes,
    )
