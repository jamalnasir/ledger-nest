from collections.abc import Callable
from dataclasses import dataclass
from decimal import Decimal
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.deps import CurrentUser
from app.auth.models import User
from app.core.db import SessionDep
from app.platform.limits import entitlements
from app.tenancy.context import bind_tenant
from app.tenancy.models import (
    MODULES,
    ROLE_LEVELS,
    Company,
    CustomRole,
    Level,
    Membership,
    MembershipCompany,
    Role,
    Tenant,
)


@dataclass(frozen=True)
class TenantAccess:
    """The signed-in user acting inside one organisation they belong to."""

    session: Session
    user: User
    tenant: Tenant
    membership: Membership
    # The company of the organisation the request works in.
    company: Company
    custom_role: CustomRole | None = None

    @property
    def role(self) -> Role:
        return self.membership.role

    def level(self, module: str) -> Level:
        """What the member may do in a module: from their custom role, or built-in role."""
        if self.custom_role is not None:
            return self.custom_role.level(module)
        return ROLE_LEVELS[self.membership.role]

    @property
    def post_limit(self) -> Decimal | None:
        return None if self.custom_role is None else self.custom_role.post_limit

    @property
    def permissions(self) -> dict[str, str]:
        return {module: self.level(module).name.lower() for module in MODULES}


def allowed_company_ids(session: Session, membership_id: int) -> set[int]:
    """The companies a member is limited to. Empty means every company."""
    return set(
        session.scalars(
            select(MembershipCompany.company_id).where(
                MembershipCompany.membership_id == membership_id
            )
        )
    )


def get_tenant_access(
    request: Request,
    session: SessionDep,
    user: CurrentUser,
    organisation_id: Annotated[int, Header(alias="X-Organisation-Id")],
    # Not called company_id: a route may have a path parameter of that name.
    header_company_id: Annotated[int | None, Header(alias="X-Company-Id")] = None,
) -> TenantAccess:
    """Checks on every request that the user belongs to the organisation they named,

    then binds that organisation and one of its companies to the database session, so
    queries are filtered to them. Without an X-Company-Id header the first active company
    the member may work in is used.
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
    if request.method not in ("GET", "HEAD", "OPTIONS") and entitlements(session, tenant).read_only:
        # The books stay readable, so nothing is lost; they cannot be added to.
        raise HTTPException(
            status.HTTP_402_PAYMENT_REQUIRED,
            "This organisation's trial or subscription has ended, so nothing can be changed. "
            "Its books can still be read and exported.",
        )
    bind_tenant(session, tenant.id)
    wanted = select(Company).where(Company.is_active).order_by(Company.id).limit(1)
    if header_company_id is not None:
        wanted = wanted.where(Company.id == header_company_id)
    allowed = allowed_company_ids(session, membership.id)
    if allowed:
        wanted = wanted.where(Company.id.in_(allowed))
    company = session.scalar(wanted)
    if company is None:
        # The same answer whether the company does not exist, belongs to someone else, or
        # is one the member may not work in.
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have access to this company")
    bind_tenant(session, tenant.id, company.id)
    custom_role = (
        None
        if membership.custom_role_id is None
        else session.get(CustomRole, membership.custom_role_id)
    )
    return TenantAccess(
        session=session,
        user=user,
        tenant=tenant,
        membership=membership,
        company=company,
        custom_role=custom_role,
    )


TenantAccessDep = Annotated[TenantAccess, Depends(get_tenant_access)]


def require_role(minimum: Role) -> Callable[[TenantAccess], TenantAccess]:
    """Dependency factory for running the organisation itself (members, companies, the
    audit log): the user must hold the built-in role `minimum` or a more powerful one.
    """

    def dependency(access: TenantAccessDep) -> TenantAccess:
        if not access.role.at_least(minimum):
            raise HTTPException(
                status.HTTP_403_FORBIDDEN, f"This needs the {minimum.value} role or higher"
            )
        return access

    return dependency


_LEVEL_WORDS = {
    Level.VIEW: "see",
    Level.DRAFT: "prepare records in",
    Level.POST: "post in",
    Level.ADMIN: "administer",
}
_MODULE_WORDS = {"ledger": "the general ledger"}


def require_level(module: str, minimum: Level) -> Callable[[TenantAccess], TenantAccess]:
    """Dependency factory for a module's routes: the member's level there must be at
    least `minimum`.
    """

    def dependency(access: TenantAccessDep) -> TenantAccess:
        if access.level(module) < minimum:
            raise HTTPException(
                status.HTTP_403_FORBIDDEN,
                f"Your role does not let you {_LEVEL_WORDS[minimum]} "
                f"{_MODULE_WORDS.get(module, module)}",
            )
        return access

    return dependency


AdminAccess = Annotated[TenantAccess, Depends(require_role(Role.ADMIN))]
