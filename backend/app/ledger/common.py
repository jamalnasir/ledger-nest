from dataclasses import dataclass
from typing import Any

from sqlalchemy.orm import Session

from app.audit.service import RequestInfo, record_audit


@dataclass(frozen=True)
class Actor:
    """Who is making a change, and in which organisation."""

    tenant_id: int
    user_id: int | None = None
    info: RequestInfo | None = None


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
