from dataclasses import dataclass
from typing import Annotated, Any

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.audit.models import AuditLog


@dataclass(frozen=True)
class RequestInfo:
    ip_address: str | None
    user_agent: str | None


def get_request_info(request: Request) -> RequestInfo:
    user_agent = request.headers.get("user-agent")
    return RequestInfo(
        ip_address=request.client.host if request.client else None,
        user_agent=user_agent[:255] if user_agent else None,
    )


RequestInfoDep = Annotated[RequestInfo, Depends(get_request_info)]


def record_audit(
    session: Session,
    action: str,
    *,
    info: RequestInfo | None = None,
    actor_user_id: int | None = None,
    tenant_id: int | None = None,
    entity_type: str | None = None,
    entity_id: int | str | None = None,
    changes: dict[str, Any] | None = None,
) -> None:
    """Add an audit entry to the session. It is saved in the caller's transaction,

    so the entry exists if and only if the change it describes was committed.
    """
    session.add(
        AuditLog(
            tenant_id=tenant_id,
            actor_user_id=actor_user_id,
            action=action,
            entity_type=entity_type,
            entity_id=None if entity_id is None else str(entity_id),
            changes=changes,
            ip_address=info.ip_address if info else None,
            user_agent=info.user_agent if info else None,
        )
    )
