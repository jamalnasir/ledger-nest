import re
import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import RequestInfo, record_audit
from app.auth.models import User
from app.ledger.common import Actor
from app.ledger.setup import set_up_ledger
from app.tenancy.models import Membership, Role, Tenant
from app.tenancy.schemas import OrganisationOut


def _make_slug(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "org"
    return f"{base}-{secrets.token_hex(3)}"


def create_organisation(
    session: Session, name: str, base_currency: str, *, owner: User, info: RequestInfo | None
) -> tuple[Tenant, Membership]:
    """Creates an organisation with `owner` as its first member. Does not commit."""
    tenant = Tenant(name=name, slug=_make_slug(name), base_currency=base_currency)
    session.add(tenant)
    session.flush()
    membership = Membership(tenant_id=tenant.id, user_id=owner.id, role=Role.OWNER)
    session.add(membership)
    record_audit(
        session,
        "organisation.created",
        info=info,
        actor_user_id=owner.id,
        tenant_id=tenant.id,
        entity_type="organisation",
        entity_id=tenant.id,
        changes={"name": name, "base_currency": base_currency},
    )
    # Every organisation starts with a chart of accounts and its first financial year.
    set_up_ledger(session, Actor(tenant_id=tenant.id, user_id=owner.id, info=info))
    return tenant, membership


def list_organisations(session: Session, user_id: int) -> list[OrganisationOut]:
    rows = session.execute(
        select(Tenant, Membership.role)
        .join(Membership, Membership.tenant_id == Tenant.id)
        .where(Membership.user_id == user_id, Tenant.is_active)
        .order_by(Tenant.name)
    )
    return [to_organisation_out(tenant, role) for tenant, role in rows]


def to_organisation_out(tenant: Tenant, role: Role) -> OrganisationOut:
    return OrganisationOut(
        id=tenant.id,
        name=tenant.name,
        slug=tenant.slug,
        base_currency=tenant.base_currency,
        role=role,
    )
