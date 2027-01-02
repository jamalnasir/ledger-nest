import re
import secrets

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import RequestInfo, record_audit
from app.auth.models import User
from app.ledger.common import Actor
from app.ledger.setup import set_up_ledger
from app.platform.service import start_subscription
from app.tenancy.companies import to_company_out
from app.tenancy.context import company_context, tenant_context
from app.tenancy.models import (
    MODULES,
    ROLE_LEVELS,
    Company,
    CustomRole,
    Membership,
    MembershipCompany,
    Role,
    Tenant,
)
from app.tenancy.schemas import CompanyIn, OrganisationOut


def _make_slug(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "org"
    return f"{base}-{secrets.token_hex(3)}"


def create_organisation(
    session: Session, name: str, base_currency: str, *, owner: User, info: RequestInfo | None
) -> tuple[Tenant, Membership]:
    """Creates an organisation with `owner` as its first member. Does not commit."""
    tenant = Tenant(name=name, slug=_make_slug(name), base_currency=base_currency)
    start_subscription(session, tenant)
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
    # Every organisation starts with one company, which has the organisation's name.
    create_company(
        session, tenant, CompanyIn(name=name, base_currency=base_currency), owner.id, info
    )
    return tenant, membership


def create_company(
    session: Session,
    tenant: Tenant,
    body: CompanyIn,
    actor_user_id: int | None,
    info: RequestInfo | None,
    *,
    audited: bool = False,
) -> Company:
    """Adds a company with a chart of accounts and its first financial year."""
    from app.tenancy.companies import add_company  # noqa: PLC0415

    with tenant_context(tenant.id):
        company = add_company(session, tenant, body)
        with company_context(session, company.id):
            set_up_ledger(
                session,
                Actor(tenant_id=tenant.id, company_id=company.id, user_id=actor_user_id, info=info),
            )
    if audited:
        record_audit(
            session,
            "company.created",
            info=info,
            actor_user_id=actor_user_id,
            tenant_id=tenant.id,
            entity_type="company",
            entity_id=company.id,
            changes={"name": company.name, "base_currency": company.base_currency},
        )
    return company


def list_organisations(session: Session, user_id: int) -> list[OrganisationOut]:
    rows = session.execute(
        select(Tenant, Membership)
        .join(Membership, Membership.tenant_id == Tenant.id)
        .where(Membership.user_id == user_id, Tenant.is_active)
        .order_by(Tenant.name)
    ).all()
    return [to_organisation_out(session, tenant, membership) for tenant, membership in rows]


def to_organisation_out(
    session: Session, tenant: Tenant, membership: Membership
) -> OrganisationOut:
    """The organisation as one member sees it: their rights and their companies."""
    allowed = set(
        session.scalars(
            select(MembershipCompany.company_id).where(
                MembershipCompany.membership_id == membership.id
            )
        )
    )
    with tenant_context(tenant.id):
        wanted = select(Company).where(Company.is_active).order_by(Company.id)
        if allowed:
            wanted = wanted.where(Company.id.in_(allowed))
        companies = session.scalars(wanted).all()
    custom = (
        None
        if membership.custom_role_id is None
        else session.get(CustomRole, membership.custom_role_id)
    )
    return OrganisationOut(
        id=tenant.id,
        name=tenant.name,
        slug=tenant.slug,
        base_currency=tenant.base_currency,
        role=membership.role,
        custom_role_name=None if custom is None else custom.name,
        permissions={
            module: (custom.level(module) if custom else ROLE_LEVELS[membership.role]).name.lower()
            for module in MODULES
        },
        post_limit=None if custom is None else custom.post_limit,
        companies=[to_company_out(c) for c in companies],
    )
