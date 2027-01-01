from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar

_current_tenant_id: ContextVar[int | None] = ContextVar("current_tenant_id", default=None)


class TenantContextError(RuntimeError):
    """Raised when tenant-scoped data is touched without, or outside, the active tenant."""


def get_current_tenant_id() -> int | None:
    return _current_tenant_id.get()


def require_current_tenant_id() -> int:
    tenant_id = _current_tenant_id.get()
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
