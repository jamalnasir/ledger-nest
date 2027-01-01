"""Invitations to join an organisation."""

from datetime import timedelta

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit.service import RequestInfo, record_audit
from app.auth.models import User
from app.auth.tokens import hash_refresh_token, new_refresh_token
from app.core import mail
from app.core.config import get_settings
from app.core.db import utcnow
from app.tenancy.models import Invitation, Membership, Role, Tenant

LIFETIME = timedelta(days=7)
_INVALID = "This invitation is no longer valid. Ask for a new one."


def accept_url(raw_token: str) -> str:
    return mail.link(f"/accept-invitation?token={raw_token}")


def pending(session: Session, tenant_id: int) -> list[Invitation]:
    """Invitations that can still be accepted, newest first."""
    return list(
        session.scalars(
            select(Invitation)
            .where(
                Invitation.tenant_id == tenant_id,
                Invitation.accepted_at.is_(None),
                Invitation.revoked_at.is_(None),
                Invitation.expires_at > utcnow(),
            )
            .order_by(Invitation.id.desc())
        )
    )


def create(
    session: Session,
    tenant: Tenant,
    inviter: User,
    email: str,
    role: Role,
    info: RequestInfo | None,
) -> tuple[Invitation, str]:
    """Creates an invitation and returns it with the token for its link.

    An earlier invitation to the same address stops working, so one link is live at most.
    """
    email = email.lower()
    member = session.scalar(
        select(func.count(Membership.id))
        .join(User, User.id == Membership.user_id)
        .where(Membership.tenant_id == tenant.id, User.email == email)
    )
    if member:
        raise HTTPException(status.HTTP_409_CONFLICT, "This person is already a member")
    now = utcnow()
    for earlier in pending(session, tenant.id):
        if earlier.email == email:
            earlier.revoked_at = now
    raw_token, token_hash = new_refresh_token()
    invitation = Invitation(
        tenant_id=tenant.id,
        email=email,
        role=role,
        token_hash=token_hash,
        invited_by_id=inviter.id,
        expires_at=now + LIFETIME,
    )
    session.add(invitation)
    session.flush()
    record_audit(
        session,
        "invitation.sent",
        info=info,
        actor_user_id=inviter.id,
        tenant_id=tenant.id,
        entity_type="invitation",
        entity_id=invitation.id,
        changes={"email": email, "role": role.value},
    )
    return invitation, raw_token


def email_for(tenant: Tenant, inviter: User, invitation: Invitation, raw_token: str) -> mail.Email:
    app_name = get_settings().app_name
    return mail.Email(
        to=invitation.email,
        subject=f"{inviter.full_name} invited you to {tenant.name} on {app_name}",
        body=(
            f"Hello,\n\n{inviter.full_name} invited you to join {tenant.name} on {app_name} "
            f"as {invitation.role.value}. To accept, open this link within 7 days:\n\n"
            f"{accept_url(raw_token)}\n\n"
            "If you were not expecting this, ignore this email.\n"
        ),
    )


def revoke(session: Session, tenant: Tenant, invitation_id: int, actor: User) -> None:
    invitation = session.scalar(
        select(Invitation).where(Invitation.id == invitation_id, Invitation.tenant_id == tenant.id)
    )
    if invitation is None or invitation.accepted_at is not None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invitation not found")
    if invitation.revoked_at is None:
        invitation.revoked_at = utcnow()
        record_audit(
            session,
            "invitation.revoked",
            actor_user_id=actor.id,
            tenant_id=tenant.id,
            entity_type="invitation",
            entity_id=invitation.id,
            changes={"email": invitation.email},
        )


def find(session: Session, raw_token: str, *, lock: bool = False) -> tuple[Invitation, Tenant]:
    """The invitation a link's token belongs to, if it can still be accepted."""
    statement = select(Invitation).where(Invitation.token_hash == hash_refresh_token(raw_token))
    if lock:
        statement = statement.with_for_update()
    invitation = session.scalar(statement)
    if (
        invitation is None
        or invitation.accepted_at is not None
        or invitation.revoked_at is not None
        or invitation.expires_at <= utcnow()
    ):
        raise HTTPException(status.HTTP_404_NOT_FOUND, _INVALID)
    tenant = session.get(Tenant, invitation.tenant_id)
    if tenant is None or not tenant.is_active:
        raise HTTPException(status.HTTP_404_NOT_FOUND, _INVALID)
    return invitation, tenant


def accept(
    session: Session, raw_token: str, user: User, info: RequestInfo | None
) -> tuple[Tenant, Membership]:
    """Makes `user` a member. The invitation must have been sent to the user's address."""
    invitation, tenant = find(session, raw_token, lock=True)
    if invitation.email != user.email:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            f"This invitation was sent to {invitation.email}. Sign in with that address.",
        )
    now = utcnow()
    membership = session.scalar(
        select(Membership).where(Membership.tenant_id == tenant.id, Membership.user_id == user.id)
    )
    if membership is None:
        membership = Membership(tenant_id=tenant.id, user_id=user.id, role=invitation.role)
        session.add(membership)
        session.flush()
        record_audit(
            session,
            "member.added",
            info=info,
            actor_user_id=user.id,
            tenant_id=tenant.id,
            entity_type="membership",
            entity_id=membership.id,
            changes={
                "user_id": user.id,
                "email": user.email,
                "role": invitation.role.value,
                "invitation_id": invitation.id,
            },
        )
    invitation.accepted_at = now
    # Opening the link proves the person reads mail sent to this address.
    if user.email_verified_at is None:
        user.email_verified_at = now
    return tenant, membership
