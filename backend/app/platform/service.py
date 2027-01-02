"""Running the service: plans, and the organisations that use it.

Everything here is for a platform admin, who is nobody's member: it reads across
organisations, so each query names the organisation it is about.
"""

from datetime import UTC, timedelta

from fastapi import HTTPException, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.audit.service import RequestInfo, record_audit
from app.auth.models import User
from app.core.db import utcnow
from app.platform import limits
from app.platform.models import FEATURES, Plan
from app.platform.schemas import (
    PlanIn,
    PlanOut,
    PlatformOrganisationIn,
    PlatformOrganisationOut,
    PlatformSummaryOut,
    SubscriptionOut,
    UsageOut,
)
from app.tenancy.models import Membership, Role, Tenant


def plan_out(session: Session, plan: Plan, default_id: int | None = None) -> PlanOut:
    on_plan = Tenant.plan_id == plan.id
    if plan.id == default_id:
        on_plan = or_(on_plan, Tenant.plan_id.is_(None))
    return PlanOut(
        id=plan.id,
        code=plan.code,
        name=plan.name,
        description=plan.description,
        price_note=plan.price_note,
        max_companies=plan.max_companies,
        max_members=plan.max_members,
        max_documents_per_month=plan.max_documents_per_month,
        max_ai_calls_per_month=plan.max_ai_calls_per_month,
        features=[name for name in plan.features if name in FEATURES],
        trial_days=plan.trial_days,
        is_default=plan.is_default,
        is_active=plan.is_active,
        organisations=session.scalar(select(func.count(Tenant.id)).where(on_plan)) or 0,
    )


def _usage_out(session: Session, tenant_id: int) -> UsageOut:
    used = limits.usage(session, tenant_id)
    return UsageOut(
        companies=used.companies,
        members=used.members,
        documents_this_month=used.documents_this_month,
        ai_calls_this_month=used.ai_calls_this_month,
    )


def subscription_out(session: Session, tenant: Tenant) -> SubscriptionOut:
    found = limits.entitlements(session, tenant)
    return SubscriptionOut(
        plan=plan_out(session, found.plan),
        status=found.status,
        trial_ends_at=found.trial_ends_at,
        read_only=found.read_only,
        features=sorted(found.features),
        usage=_usage_out(session, tenant.id),
    )


def start_subscription(session: Session, tenant: Tenant) -> None:
    """Puts a new organisation on the default plan, with its trial if the plan has one."""
    plan = limits.default_plan(session)
    tenant.plan_id = plan.id
    if plan.trial_days > 0:
        tenant.subscription_status = "trialing"
        tenant.trial_ends_at = utcnow() + timedelta(days=plan.trial_days)


# --- Plans ---------------------------------------------------------------------------


def list_plans(session: Session) -> list[PlanOut]:
    default_id = limits.default_plan(session).id
    plans = session.scalars(select(Plan).order_by(Plan.id)).all()
    return [plan_out(session, plan, default_id) for plan in plans]


def _get_plan(session: Session, plan_id: int) -> Plan:
    plan = session.get(Plan, plan_id)
    if plan is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Plan not found")
    return plan


def save_plan(session: Session, body: PlanIn, plan_id: int | None = None) -> PlanOut:
    existing = session.scalar(select(Plan.id).where(Plan.code == body.code))
    if existing is not None and existing != plan_id:
        raise HTTPException(status.HTTP_409_CONFLICT, f"There is already a plan {body.code}")
    default = limits.default_plan(session)
    plan = _get_plan(session, plan_id) if plan_id is not None else Plan()
    if plan.id == default.id and not (body.is_default and body.is_active):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This is the plan new organisations get. Make another plan the default first.",
        )
    for field, value in body.model_dump().items():
        setattr(plan, field, value)
    session.add(plan)
    if body.is_default and default.id != plan.id:
        default.is_default = False
    session.flush()
    return plan_out(session, plan, plan.id if plan.is_default else default.id)


# --- Organisations -------------------------------------------------------------------


def _organisation_out(session: Session, tenant: Tenant) -> PlatformOrganisationOut:
    found = limits.entitlements(session, tenant)
    owners = session.scalars(
        select(User.email)
        .join(Membership, Membership.user_id == User.id)
        .where(Membership.tenant_id == tenant.id, Membership.role == Role.OWNER)
        .order_by(User.email)
    ).all()
    return PlatformOrganisationOut(
        id=tenant.id,
        name=tenant.name,
        slug=tenant.slug,
        is_active=tenant.is_active,
        plan_code=found.plan.code,
        plan_name=found.plan.name,
        status=found.status,
        trial_ends_at=found.trial_ends_at,
        read_only=found.read_only,
        feature_overrides={name: bool(on) for name, on in (tenant.feature_overrides or {}).items()},
        owner_emails=list(owners),
        created_at=tenant.created_at.replace(tzinfo=UTC),
        usage=_usage_out(session, tenant.id),
    )


def list_organisations(
    session: Session, *, query: str | None, limit: int, offset: int
) -> tuple[list[PlatformOrganisationOut], int]:
    filters = []
    if query:
        pattern = f"%{query.strip().lower()}%"
        owned = (
            select(Membership.tenant_id)
            .join(User, User.id == Membership.user_id)
            .where(func.lower(User.email).like(pattern))
        )
        filters.append(or_(func.lower(Tenant.name).like(pattern), Tenant.id.in_(owned)))
    total = session.scalar(select(func.count(Tenant.id)).where(*filters)) or 0
    tenants = session.scalars(
        select(Tenant).where(*filters).order_by(Tenant.id.desc()).limit(limit).offset(offset)
    ).all()
    return [_organisation_out(session, tenant) for tenant in tenants], total


def get_organisation(session: Session, tenant_id: int) -> Tenant:
    tenant = session.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Organisation not found")
    return tenant


def update_organisation(
    session: Session,
    tenant: Tenant,
    body: PlatformOrganisationIn,
    *,
    actor: User,
    info: RequestInfo,
) -> PlatformOrganisationOut:
    changes: dict[str, object] = {}
    if body.plan_code is not None:
        plan = session.scalar(select(Plan).where(Plan.code == body.plan_code, Plan.is_active))
        if plan is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown plan")
        if tenant.plan_id != plan.id:
            changes["plan"] = plan.code
            tenant.plan_id = plan.id
    if body.status is not None and body.status != tenant.subscription_status:
        changes["status"] = body.status
        tenant.subscription_status = body.status
    if body.clear_trial:
        if tenant.trial_ends_at is not None:
            changes["trial_ends_at"] = None
        tenant.trial_ends_at = None
    elif body.trial_ends_at is not None:
        changes["trial_ends_at"] = body.trial_ends_at.isoformat()
        tenant.trial_ends_at = body.trial_ends_at
    if body.is_active is not None and body.is_active != tenant.is_active:
        changes["is_active"] = body.is_active
        tenant.is_active = body.is_active
    if body.feature_overrides is not None and body.feature_overrides != (
        tenant.feature_overrides or {}
    ):
        changes["feature_overrides"] = body.feature_overrides
        tenant.feature_overrides = body.feature_overrides or None
    if changes:
        session.flush()
        # Recorded in the organisation's own audit log: its admins can see what the
        # service's operator changed.
        record_audit(
            session,
            "platform.organisation_changed",
            info=info,
            actor_user_id=actor.id,
            tenant_id=tenant.id,
            entity_type="organisation",
            entity_id=tenant.id,
            changes=changes,
        )
    return _organisation_out(session, tenant)


def summary(session: Session) -> PlatformSummaryOut:
    def count(*where: object) -> int:
        return session.scalar(select(func.count(Tenant.id)).where(*where)) or 0  # type: ignore[arg-type]

    return PlatformSummaryOut(
        organisations=count(),
        active=count(Tenant.is_active, Tenant.subscription_status == "active"),
        trialing=count(Tenant.is_active, Tenant.subscription_status == "trialing"),
        suspended=count(Tenant.is_active.is_(False)),
        users=session.scalar(select(func.count(User.id)).where(User.is_active)) or 0,
        features=FEATURES,
    )
