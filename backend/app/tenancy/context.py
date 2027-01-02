"""The active tenant and company.

In a request the tenant (an organisation) and one of its companies are bound to the
database session (`bind_tenant`), after the user's membership has been checked. Outside
requests (workers, scripts, tests) a block of code can be run for one tenant and company
with `tenant_context`.

A tenant always has at least one company. Where no company is named, the tenant's first
company is used, so code written for a single set of books keeps working.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

from sqlalchemy import text
from sqlalchemy.orm import Session

_SESSION_KEY = "tenant_id"
_COMPANY_KEY = "company_id"
_DEFAULTS_KEY = "default_companies"
_current_tenant_id: ContextVar[int | None] = ContextVar("current_tenant_id", default=None)
_current_company_id: ContextVar[int | None] = ContextVar("current_company_id", default=None)


class TenantContextError(RuntimeError):
    """Raised when tenant-scoped data is touched without, or outside, the active tenant."""


def bind_tenant(session: Session, tenant_id: int, company_id: int | None = None) -> None:
    """Make `tenant_id`, and optionally one of its companies, active for this session."""
    session.info[_SESSION_KEY] = tenant_id
    if company_id is None:
        session.info.pop(_COMPANY_KEY, None)
    else:
        session.info[_COMPANY_KEY] = company_id


def active_tenant_id(session: Session) -> int | None:
    bound: int | None = session.info.get(_SESSION_KEY)
    return bound if bound is not None else _current_tenant_id.get()


def require_tenant_id(session: Session) -> int:
    tenant_id = active_tenant_id(session)
    if tenant_id is None:
        raise TenantContextError("No active tenant: tenant-scoped data needs a tenant context.")
    return tenant_id


def require_company_id(session: Session) -> int:
    """The active company: the one bound or set in context, else the tenant's first."""
    bound: int | None = session.info.get(_COMPANY_KEY)
    if bound is None and session.info.get(_SESSION_KEY) is None:
        bound = _current_company_id.get()
    if bound is not None:
        return bound

    tenant_id = require_tenant_id(session)
    defaults: dict[int, int] = session.info.setdefault(_DEFAULTS_KEY, {})
    if tenant_id not in defaults:
        # Plain SQL on the session's connection: no ORM events, no flush.
        first = (
            session.connection()
            .execute(
                text("SELECT MIN(id) FROM companies WHERE tenant_id = :tenant_id"),
                {"tenant_id": tenant_id},
            )
            .scalar()
        )
        if first is None:
            raise TenantContextError(f"Tenant {tenant_id} has no company.")
        defaults[tenant_id] = int(first)
    return defaults[tenant_id]


@contextmanager
def tenant_context(tenant_id: int, company_id: int | None = None) -> Iterator[None]:
    """Make `tenant_id` the active tenant for the enclosed block, and `company_id` the
    active company (the tenant's first company if left out).
    """
    tenant_token = _current_tenant_id.set(tenant_id)
    company_token = _current_company_id.set(company_id)
    try:
        yield
    finally:
        _current_company_id.reset(company_token)
        _current_tenant_id.reset(tenant_token)


@contextmanager
def company_context(session: Session, company_id: int) -> Iterator[None]:
    """Work in another company of the same tenant for a moment, such as the one just made."""
    previous = session.info.get(_COMPANY_KEY)
    company_token = _current_company_id.set(company_id)
    session.info[_COMPANY_KEY] = company_id
    try:
        yield
    finally:
        _current_company_id.reset(company_token)
        if previous is None:
            session.info.pop(_COMPANY_KEY, None)
        else:
            session.info[_COMPANY_KEY] = previous
