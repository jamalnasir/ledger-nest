from datetime import UTC
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.audit.models import AuditLog
from app.audit.service import RequestInfo, RequestInfoDep, record_audit
from app.auth.deps import CurrentUser
from app.auth.links import send_quietly
from app.auth.models import User
from app.core.config import get_settings
from app.core.db import SessionDep
from app.ledger.models import JournalEntry
from app.platform import limits
from app.platform.schemas import SubscriptionOut
from app.platform.service import subscription_out
from app.tenancy import companies, invitations
from app.tenancy.context import company_context
from app.tenancy.deps import AdminAccess, TenantAccess, TenantAccessDep, allowed_company_ids
from app.tenancy.models import (
    MODULES,
    Company,
    CustomRole,
    Invitation,
    Membership,
    MembershipCompany,
    Role,
)
from app.tenancy.schemas import (
    AuditEntryOut,
    AuditPageOut,
    CompanyIn,
    CompanyOut,
    InvitationAcceptIn,
    InvitationCreatedOut,
    InvitationIn,
    InvitationInfoOut,
    InvitationOut,
    MemberAddIn,
    MemberOut,
    MemberUpdateIn,
    OrganisationCreateIn,
    OrganisationOut,
    OrganisationUpdateIn,
    RoleIn,
    RoleOut,
)
from app.tenancy.service import (
    create_company,
    create_organisation,
    list_organisations,
    to_organisation_out,
)

router = APIRouter(prefix="/organisations", tags=["organisations"])


@router.get("", response_model=list[OrganisationOut])
def list_mine(user: CurrentUser, session: SessionDep) -> list[OrganisationOut]:
    """The organisations the signed-in user belongs to."""
    return list_organisations(session, user.id)


@router.post("", response_model=OrganisationOut, status_code=status.HTTP_201_CREATED)
def create(
    body: OrganisationCreateIn, user: CurrentUser, session: SessionDep, info: RequestInfoDep
) -> OrganisationOut:
    """Creates an organisation; the creator becomes its owner."""
    tenant, membership = create_organisation(
        session, body.name, body.base_currency, owner=user, info=info
    )
    session.commit()
    return to_organisation_out(session, tenant, membership)


@router.get("/current", response_model=OrganisationOut)
def get_current(access: TenantAccessDep) -> OrganisationOut:
    return to_organisation_out(access.session, access.tenant, access.membership)


@router.patch("/current", response_model=OrganisationOut)
def update_current(
    body: OrganisationUpdateIn, access: AdminAccess, info: RequestInfoDep
) -> OrganisationOut:
    tenant = access.tenant
    if body.name != tenant.name:
        record_audit(
            access.session,
            "organisation.updated",
            info=info,
            actor_user_id=access.user.id,
            tenant_id=tenant.id,
            entity_type="organisation",
            entity_id=tenant.id,
            changes={"name": {"from": tenant.name, "to": body.name}},
        )
        tenant.name = body.name
        access.session.commit()
    return to_organisation_out(access.session, tenant, access.membership)


@router.get("/current/plan", response_model=SubscriptionOut)
def get_plan(access: TenantAccessDep) -> SubscriptionOut:
    """The organisation's plan, what it allows and how much of it is used."""
    return subscription_out(access.session, access.tenant)


# --- Companies -----------------------------------------------------------------------


@router.get("/current/companies", response_model=list[CompanyOut])
def list_companies(access: TenantAccessDep) -> list[CompanyOut]:
    """Every company of the organisation, including those no longer in use."""
    return [companies.to_company_out(c) for c in companies.list_companies(access.session)]


@router.post("/current/companies", response_model=CompanyOut, status_code=status.HTTP_201_CREATED)
def add_company(body: CompanyIn, access: AdminAccess, info: RequestInfoDep) -> CompanyOut:
    """Adds a company with its own books: a chart of accounts and a first financial year."""
    limits.check_can_add_company(access.session, access.tenant)
    company = create_company(
        access.session, access.tenant, body, access.user.id, info, audited=True
    )
    access.session.commit()
    return companies.to_company_out(company)


@router.put("/current/companies/{company_id}", response_model=CompanyOut)
def update_company(
    company_id: int, body: CompanyIn, access: AdminAccess, info: RequestInfoDep
) -> CompanyOut:
    """Changes a company's details. Its currency is fixed once it has journal entries."""
    session = access.session
    company = companies.get_company(session, company_id, lock=True)
    with company_context(session, company.id):
        has_entries = bool(session.scalar(select(func.count(JournalEntry.id))))
    companies.update_company(
        session, company, body, has_entries=has_entries, actor_user_id=access.user.id, info=info
    )
    session.commit()
    return companies.to_company_out(company)


# --- Members -------------------------------------------------------------------------


def _member_out(session: Session, membership: Membership, user: User) -> MemberOut:
    custom = (
        None
        if membership.custom_role_id is None
        else session.get(CustomRole, membership.custom_role_id)
    )
    return MemberOut(
        id=membership.id,
        user_id=user.id,
        email=user.email,
        full_name=user.full_name,
        role=membership.role,
        custom_role_id=membership.custom_role_id,
        custom_role_name=None if custom is None else custom.name,
        company_ids=sorted(allowed_company_ids(session, membership.id)),
        # MySQL returns this server-set DATETIME without a zone; it is UTC.
        joined_at=membership.created_at.replace(tzinfo=UTC),
    )


def _get_member(access: TenantAccess, membership_id: int) -> tuple[Membership, User]:
    # Always filtered by the active organisation: a membership id from another
    # organisation is simply not found.
    row = access.session.execute(
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(Membership.id == membership_id, Membership.tenant_id == access.tenant.id)
        .with_for_update()
    ).one_or_none()
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Member not found")
    return row[0], row[1]


def _owner_count(session: Session, tenant_id: int) -> int:
    # The owner rows are locked so that two requests cannot each remove a different owner.
    owners = session.scalars(
        select(Membership.id)
        .where(Membership.tenant_id == tenant_id, Membership.role == Role.OWNER)
        .with_for_update()
    ).all()
    return len(owners)


def _check_owner_rules(access: TenantAccess, target: Membership, new_role: Role | None) -> None:
    """Rules for changing (`new_role`) or removing (`new_role=None`) a member."""
    actor_is_owner = access.role is Role.OWNER
    if not actor_is_owner and (target.role is Role.OWNER or new_role is Role.OWNER):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an owner can manage owners")
    if (
        target.role is Role.OWNER
        and new_role is not Role.OWNER
        and _owner_count(access.session, access.tenant.id) <= 1
    ):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "An organisation must keep at least one owner"
        )


@router.get("/current/members", response_model=list[MemberOut])
def list_members(access: AdminAccess) -> list[MemberOut]:
    rows = access.session.execute(
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(Membership.tenant_id == access.tenant.id)
        .order_by(User.full_name, User.id)
    )
    return [_member_out(access.session, membership, user) for membership, user in rows]


@router.post("/current/members", response_model=MemberOut, status_code=status.HTTP_201_CREATED)
def add_member(body: MemberAddIn, access: AdminAccess, info: RequestInfoDep) -> MemberOut:
    """Adds a person who already has an account. Invitations by email are not built yet."""
    session = access.session
    if body.role is Role.OWNER and access.role is not Role.OWNER:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an owner can manage owners")
    limits.check_can_add_member(session, access.tenant)

    user = session.scalar(select(User).where(User.email == body.email.lower(), User.is_active))
    if user is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND,
            "No account with this email. Ask them to sign up first.",
        )
    already_member = session.scalar(
        select(func.count(Membership.id)).where(
            Membership.tenant_id == access.tenant.id, Membership.user_id == user.id
        )
    )
    if already_member:
        raise HTTPException(status.HTTP_409_CONFLICT, "This person is already a member")

    membership = Membership(tenant_id=access.tenant.id, user_id=user.id, role=body.role)
    session.add(membership)
    session.flush()
    record_audit(
        session,
        "member.added",
        info=info,
        actor_user_id=access.user.id,
        tenant_id=access.tenant.id,
        entity_type="membership",
        entity_id=membership.id,
        changes={"user_id": user.id, "email": user.email, "role": body.role.value},
    )
    session.commit()
    return _member_out(access.session, membership, user)


def _get_role(access: TenantAccess, role_id: int) -> CustomRole:
    role = access.session.scalar(
        select(CustomRole).where(CustomRole.id == role_id, CustomRole.tenant_id == access.tenant.id)
    )
    if role is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Role not found")
    return role


@router.patch("/current/members/{membership_id}", response_model=MemberOut)
def change_member(
    membership_id: int, body: MemberUpdateIn, access: AdminAccess, info: RequestInfoDep
) -> MemberOut:
    """Changes a member's role (built-in or custom) and the companies they may work in."""
    session = access.session
    membership, user = _get_member(access, membership_id)
    if body.role is not None and body.custom_role_id is not None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Give a built-in role or a custom role, not both"
        )
    changes: dict[str, object] = {"user_id": user.id}

    # A member with a custom role is a viewer as far as running the organisation goes.
    new_role = Role.VIEWER if body.custom_role_id is not None else body.role
    custom = None if body.custom_role_id is None else _get_role(access, body.custom_role_id)
    if new_role is not None and (
        new_role is not membership.role
        or (custom.id if custom else None) != membership.custom_role_id
    ):
        _check_owner_rules(access, membership, new_role)
        old = session.get(CustomRole, membership.custom_role_id or 0)
        changes["role"] = {
            "from": old.name if old else membership.role.value,
            "to": custom.name if custom else new_role.value,
        }
        membership.role = new_role
        membership.custom_role_id = custom.id if custom else None

    if body.company_ids is not None:
        wanted = set(body.company_ids)
        known = set(session.scalars(select(Company.id).where(Company.id.in_(wanted))))
        if wanted - known:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown company")
        if wanted and membership.role is Role.OWNER:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "An owner works in every company"
            )
        current = allowed_company_ids(session, membership.id)
        if wanted != current:
            session.execute(
                delete(MembershipCompany).where(MembershipCompany.membership_id == membership.id)
            )
            session.add_all(
                MembershipCompany(membership_id=membership.id, company_id=company_id)
                for company_id in sorted(wanted)
            )
            changes["company_ids"] = {"from": sorted(current), "to": sorted(wanted)}

    if len(changes) > 1:
        record_audit(
            session,
            "member.role_changed" if "role" in changes else "member.access_changed",
            info=info,
            actor_user_id=access.user.id,
            tenant_id=access.tenant.id,
            entity_type="membership",
            entity_id=membership.id,
            changes=changes,
        )
        session.commit()
    return _member_out(session, membership, user)


# --- Custom roles --------------------------------------------------------------------


def _role_out(session: Session, role: CustomRole) -> RoleOut:
    members = session.scalar(
        select(func.count(Membership.id)).where(Membership.custom_role_id == role.id)
    )
    return RoleOut(
        id=role.id,
        name=role.name,
        permissions={module: role.level(module).name.lower() for module in MODULES},
        post_limit=role.post_limit,
        members=members or 0,
    )


def _check_role_name(access: TenantAccess, name: str, except_id: int | None = None) -> None:
    existing = access.session.scalar(
        select(CustomRole.id).where(
            CustomRole.tenant_id == access.tenant.id, CustomRole.name == name
        )
    )
    if existing is not None and existing != except_id:
        raise HTTPException(status.HTTP_409_CONFLICT, "There is already a role with this name")


@router.get("/current/roles", response_model=list[RoleOut])
def list_roles(access: AdminAccess) -> list[RoleOut]:
    """The roles this organisation has made, besides the five built-in ones."""
    roles = access.session.scalars(
        select(CustomRole).where(CustomRole.tenant_id == access.tenant.id).order_by(CustomRole.name)
    ).all()
    return [_role_out(access.session, role) for role in roles]


@router.post("/current/roles", response_model=RoleOut, status_code=status.HTTP_201_CREATED)
def create_role(body: RoleIn, access: AdminAccess, info: RequestInfoDep) -> RoleOut:
    limits.check_feature(access.session, access.tenant, "custom_roles")
    _check_role_name(access, body.name)
    role = CustomRole(
        tenant_id=access.tenant.id,
        name=body.name,
        permissions=body.permissions,
        post_limit=body.post_limit,
    )
    access.session.add(role)
    access.session.flush()
    _audit_role(access, info, "role.created", role)
    access.session.commit()
    return _role_out(access.session, role)


@router.put("/current/roles/{role_id}", response_model=RoleOut)
def update_role(role_id: int, body: RoleIn, access: AdminAccess, info: RequestInfoDep) -> RoleOut:
    role = _get_role(access, role_id)
    _check_role_name(access, body.name, except_id=role.id)
    role.name, role.permissions, role.post_limit = body.name, body.permissions, body.post_limit
    _audit_role(access, info, "role.updated", role)
    access.session.commit()
    return _role_out(access.session, role)


@router.delete("/current/roles/{role_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_role(role_id: int, access: AdminAccess, info: RequestInfoDep) -> None:
    role = _get_role(access, role_id)
    if _role_out(access.session, role).members:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Give its members another role before deleting this one"
        )
    _audit_role(access, info, "role.deleted", role)
    access.session.delete(role)
    access.session.commit()


def _audit_role(access: TenantAccess, info: RequestInfo, action: str, role: CustomRole) -> None:
    record_audit(
        access.session,
        action,
        info=info,
        actor_user_id=access.user.id,
        tenant_id=access.tenant.id,
        entity_type="role",
        entity_id=role.id,
        changes={
            "name": role.name,
            "permissions": role.permissions,
            "post_limit": None if role.post_limit is None else str(role.post_limit),
        },
    )


@router.delete("/current/members/{membership_id}", status_code=status.HTTP_204_NO_CONTENT)
def remove_member(membership_id: int, access: TenantAccessDep, info: RequestInfoDep) -> None:
    """Removes a member. Admins can remove others; anyone can remove themselves (leave)."""
    membership, user = _get_member(access, membership_id)
    leaving = membership.user_id == access.user.id
    if not leaving and not access.role.at_least(Role.ADMIN):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "This needs the admin role or higher")
    _check_owner_rules(access, membership, None)

    record_audit(
        access.session,
        "member.left" if leaving else "member.removed",
        info=info,
        actor_user_id=access.user.id,
        tenant_id=access.tenant.id,
        entity_type="membership",
        entity_id=membership.id,
        changes={"user_id": user.id, "email": user.email, "role": membership.role.value},
    )
    access.session.delete(membership)
    access.session.commit()


# --- Invitations ---------------------------------------------------------------------


def _invitation_fields(invitation: Invitation) -> dict[str, object]:
    return {
        "id": invitation.id,
        "email": invitation.email,
        "role": invitation.role,
        "expires_at": invitation.expires_at,
        "created_at": invitation.created_at,
    }


@router.get("/current/invitations", response_model=list[InvitationOut])
def list_invitations(access: AdminAccess) -> list[InvitationOut]:
    """Invitations that were sent and can still be accepted."""
    found = invitations.pending(access.session, access.tenant.id)
    return [InvitationOut(**_invitation_fields(invitation)) for invitation in found]


@router.post(
    "/current/invitations",
    response_model=InvitationCreatedOut,
    status_code=status.HTTP_201_CREATED,
)
def invite(body: InvitationIn, access: AdminAccess, info: RequestInfoDep) -> InvitationCreatedOut:
    """Emails a link that lets its receiver join this organisation with a role.

    It works for people with and without an account. The link is valid for 7 days.
    """
    if body.role is Role.OWNER and access.role is not Role.OWNER:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only an owner can manage owners")
    limits.check_can_add_member(access.session, access.tenant)
    invitation, raw_token = invitations.create(
        access.session, access.tenant, access.user, body.email, body.role, info
    )
    access.session.commit()
    send_quietly(invitations.email_for(access.tenant, access.user, invitation, raw_token))
    return InvitationCreatedOut(
        **_invitation_fields(invitation),
        accept_url=invitations.accept_url(raw_token),
        delivery_configured=get_settings().mail_backend != "log",
    )


@router.delete("/current/invitations/{invitation_id}", status_code=status.HTTP_204_NO_CONTENT)
def revoke_invitation(invitation_id: int, access: AdminAccess) -> None:
    """Stops an invitation that was not accepted yet from working."""
    invitations.revoke(access.session, access.tenant, invitation_id, access.user)
    access.session.commit()


@router.get("/invitations/{token}", response_model=InvitationInfoOut)
def get_invitation(token: str, session: SessionDep) -> InvitationInfoOut:
    """What an invitation link is for. Needs no sign-in: the token is the proof."""
    invitation, tenant = invitations.find(session, token)
    exists = session.scalar(select(func.count(User.id)).where(User.email == invitation.email))
    return InvitationInfoOut(
        organisation_name=tenant.name,
        email=invitation.email,
        role=invitation.role,
        account_exists=bool(exists),
    )


@router.post("/invitations/accept", response_model=OrganisationOut)
def accept_invitation(
    body: InvitationAcceptIn, user: CurrentUser, session: SessionDep, info: RequestInfoDep
) -> OrganisationOut:
    """Joins the organisation of an invitation sent to the signed-in user's address."""
    tenant, membership = invitations.accept(session, body.token, user, info)
    session.commit()
    return to_organisation_out(session, tenant, membership)


# --- Audit log -----------------------------------------------------------------------


@router.get("/current/audit-log", response_model=AuditPageOut)
def list_audit_log(
    access: AdminAccess,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    before_id: Annotated[int | None, Query(ge=1)] = None,
) -> AuditPageOut:
    """This organisation's audit entries, newest first."""
    statement = (
        select(AuditLog, User.email)
        .outerjoin(User, User.id == AuditLog.actor_user_id)
        .where(AuditLog.tenant_id == access.tenant.id)
        .order_by(AuditLog.id.desc())
        .limit(limit + 1)
    )
    if before_id is not None:
        statement = statement.where(AuditLog.id < before_id)

    rows = access.session.execute(statement).all()
    page = rows[:limit]
    items = [
        AuditEntryOut(
            id=entry.id,
            action=entry.action,
            actor_email=email,
            entity_type=entry.entity_type,
            entity_id=entry.entity_id,
            changes=entry.changes,
            ip_address=entry.ip_address,
            created_at=entry.created_at,
        )
        for entry, email in page
    ]
    return AuditPageOut(items=items, next_before_id=page[-1][0].id if len(rows) > limit else None)
