"""The active tenant.

In a request the tenant is bound to the database session (`bind_tenant`), after the user's
membership has been checked. Outside requests (workers, scripts, tests) a block of code can
be run for one tenant with `tenant_context`.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from sqlalchemy.orm import Session

_SESSION_KEY = "tenant_id"
_current_tenant_id: ContextVar[int | None] = ContextVar("current_tenant_id", default=None)


class TenantContextError(RuntimeError):
    """Raised when tenant-scoped data is touched without, or outside, the active tenant."""


def bind_tenant(session: Session, tenant_id: int) -> None:
    """Make `tenant_id` the active tenant for everything this session does."""
    session.info[_SESSION_KEY] = tenant_id


def active_tenant_id(session: Session) -> int | None:
    bound: int | None = session.info.get(_SESSION_KEY)
    return bound if bound is not None else _current_tenant_id.get()


def require_tenant_id(session: Session) -> int:
    tenant_id = active_tenant_id(session)
    if tenant_id is None:
        raise TenantContextError("No active tenant: tenant-scoped data needs a tenant context.")
    return tenant_id


@contextmanager
def tenant_context(tenant_id: int) -> Iterator[None]:
    """Make `tenant_id` the active tenant for the enclosed block."""
    token = _current_tenant_id.set(tenant_id)
    try:
        yield
    finally:
        _current_tenant_id.reset(token)
