from collections.abc import Callable
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, Header, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.deps import CurrentUser
from app.auth.models import User
from app.core.db import SessionDep
from app.tenancy.context import bind_tenant
from app.tenancy.models import Membership, Role, Tenant


@dataclass(frozen=True)
class TenantAccess:
    """The signed-in user acting inside one organisation they belong to."""

    session: Session
    user: User
    tenant: Tenant
    membership: Membership

    @property
    def role(self) -> Role:
        return self.membership.role


def get_tenant_access(
    session: SessionDep,
    user: CurrentUser,
    organisation_id: Annotated[int, Header(alias="X-Organisation-Id")],
) -> TenantAccess:
    """Checks on every request that the user belongs to the organisation they named,

    then binds that organisation to the database session so tenant-scoped queries are
    filtered to it.
    """
    row = session.execute(
        select(Tenant, Membership)
        .join(Membership, Membership.tenant_id == Tenant.id)
        .where(Tenant.id == organisation_id, Tenant.is_active, Membership.user_id == user.id)
    ).one_or_none()
    if row is None:
        # The same answer whether the organisation does not exist or the user is not in it.
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "You do not have access to this organisation"
        )

    tenant, membership = row
    bind_tenant(session, tenant.id)
    return TenantAccess(session=session, user=user, tenant=tenant, membership=membership)


TenantAccessDep = Annotated[TenantAccess, Depends(get_tenant_access)]


def require_role(minimum: Role) -> Callable[[TenantAccess], TenantAccess]:
    """Dependency factory: the user must hold `minimum` or a more powerful role."""

    def dependency(access: TenantAccessDep) -> TenantAccess:
        if not access.role.at_least(minimum):
            raise HTTPException(
                status.HTTP_403_FORBIDDEN, f"This needs the {minimum.value} role or higher"
            )
        return access

    return dependency


AdminAccess = Annotated[TenantAccess, Depends(require_role(Role.ADMIN))]
AccountantAccess = Annotated[TenantAccess, Depends(require_role(Role.ACCOUNTANT))]
ClerkAccess = Annotated[TenantAccess, Depends(require_role(Role.CLERK))]
