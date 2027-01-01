"""Demo accounts: one organisation with a user for each role.

Run `python -m app.demo` after migrations. It follows the DEMO_MODE setting:

* on: the demo organisation and accounts are created (or re-enabled);
* off: any demo accounts that exist are deactivated and signed out, so a published
  password never works on an installation that has left demo mode.
"""

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.audit.service import record_audit
from app.auth.models import RefreshToken, User
from app.auth.security import hash_password
from app.core.config import get_settings
from app.core.db import SessionFactory, get_engine, utcnow
from app.tenancy.models import Membership, Role, Tenant

DEMO_ORGANISATION = "Demo Trading Co"
DEMO_SLUG = "demo-trading-co"
# Public on purpose: it is shown on the sign-in page when demo mode is on.
DEMO_PASSWORD = "ledgernest-demo"  # noqa: S105
DEMO_ACCOUNTS: list[tuple[Role, str, str]] = [
    (Role.OWNER, "owner@demo.example.com", "Olivia Owner"),
    (Role.ADMIN, "admin@demo.example.com", "Adam Admin"),
    (Role.ACCOUNTANT, "accountant@demo.example.com", "Amira Accountant"),
    (Role.CLERK, "clerk@demo.example.com", "Chen Clerk"),
    (Role.VIEWER, "viewer@demo.example.com", "Vera Viewer"),
]
DEMO_EMAILS = [email for _, email, _ in DEMO_ACCOUNTS]


def sync_demo_data(session: Session) -> str:
    """Brings the demo accounts in line with DEMO_MODE. Safe to run on every start."""
    users = {u.email: u for u in session.scalars(select(User).where(User.email.in_(DEMO_EMAILS)))}

    if not get_settings().demo_mode:
        for user in users.values():
            user.is_active = False
        if users:
            session.execute(
                update(RefreshToken)
                .where(
                    RefreshToken.user_id.in_([u.id for u in users.values()]),
                    RefreshToken.revoked_at.is_(None),
                )
                .values(revoked_at=utcnow())
            )
        session.commit()
        return f"Demo mode is off ({len(users)} demo accounts deactivated)."

    tenant = session.scalar(select(Tenant).where(Tenant.slug == DEMO_SLUG))
    if tenant is None:
        tenant = Tenant(name=DEMO_ORGANISATION, slug=DEMO_SLUG, base_currency="USD")
        session.add(tenant)
        session.flush()
        record_audit(
            session,
            "organisation.created",
            tenant_id=tenant.id,
            entity_type="organisation",
            entity_id=tenant.id,
            changes={"name": DEMO_ORGANISATION, "base_currency": "USD", "demo": True},
        )

    for role, email, full_name in DEMO_ACCOUNTS:
        account = users.get(email)
        if account is None:
            account = User(
                email=email, password_hash=hash_password(DEMO_PASSWORD), full_name=full_name
            )
            session.add(account)
            session.flush()
        account.is_active = True
        membership = session.scalar(
            select(Membership).where(
                Membership.tenant_id == tenant.id, Membership.user_id == account.id
            )
        )
        if membership is None:
            session.add(Membership(tenant_id=tenant.id, user_id=account.id, role=role))
        else:
            membership.role = role

    session.commit()
    return f"Demo mode is on: {len(DEMO_ACCOUNTS)} demo accounts are ready."


def main() -> None:
    with SessionFactory(bind=get_engine()) as session:
        print(sync_demo_data(session))  # noqa: T201


if __name__ == "__main__":
    main()
