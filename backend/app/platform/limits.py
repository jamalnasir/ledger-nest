"""What an organisation's plan allows, and the checks that hold it to that."""

from dataclasses import dataclass
from datetime import datetime

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ai.models import AiRun
from app.core.db import utcnow
from app.platform.models import FEATURES, Plan
from app.purchases.models import Bill, BillStatus, Expense
from app.sales.models import Invoice, InvoiceStatus
from app.tenancy.models import Company, Invitation, Membership, Tenant
from app.tenancy.scoping import SKIP_TENANT_FILTER

# These counts are over all of an organisation's companies, so the company filter is
# skipped and the organisation is named in each query.
_ALL_COMPANIES = {SKIP_TENANT_FILTER: True}


@dataclass(frozen=True)
class Usage:
    companies: int
    members: int
    documents_this_month: int
    ai_calls_this_month: int


@dataclass(frozen=True)
class Entitlements:
    plan: Plan
    # active, trialing, past_due or cancelled.
    status: str
    trial_ends_at: datetime | None
    features: frozenset[str]
    # Nothing can be changed: the trial ran out, or the subscription was cancelled.
    read_only: bool


def default_plan(session: Session) -> Plan:
    plan = session.scalar(select(Plan).where(Plan.is_default).order_by(Plan.id))
    if plan is None:
        # An installation whose plans were all removed still works, without limits.
        plan = Plan(code="standard", name="Standard", features=list(FEATURES), is_default=True)
        session.add(plan)
        session.flush()
    return plan


def entitlements(session: Session, tenant: Tenant) -> Entitlements:
    plan = session.get(Plan, tenant.plan_id) if tenant.plan_id else None
    plan = plan or default_plan(session)
    features = {name for name in plan.features if name in FEATURES}
    # What was switched on or off for this organisation alone.
    for name, enabled in (tenant.feature_overrides or {}).items():
        if name in FEATURES:
            features.add(name) if enabled else features.discard(name)
    trial_over = (
        tenant.subscription_status == "trialing"
        and tenant.trial_ends_at is not None
        and _aware(tenant.trial_ends_at) < utcnow()
    )
    return Entitlements(
        plan=plan,
        status=tenant.subscription_status,
        trial_ends_at=_aware(tenant.trial_ends_at) if tenant.trial_ends_at else None,
        features=frozenset(features),
        read_only=trial_over or tenant.subscription_status == "cancelled",
    )


def _aware(moment: datetime) -> datetime:
    # MySQL returns a stored DATETIME without a zone; it is UTC.
    return moment if moment.tzinfo else moment.replace(tzinfo=utcnow().tzinfo)


def usage(session: Session, tenant_id: int) -> Usage:
    now = utcnow()
    month_start = now.date().replace(day=1)
    month_start_time = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

    def count(statement: object) -> int:
        return int(session.scalar(statement, execution_options=_ALL_COMPANIES) or 0)  # type: ignore[call-overload]

    invoices = count(
        select(func.count(Invoice.id)).where(
            Invoice.tenant_id == tenant_id,
            Invoice.status != InvoiceStatus.DRAFT,
            Invoice.invoice_date >= month_start,
        )
    )
    bills = count(
        select(func.count(Bill.id)).where(
            Bill.tenant_id == tenant_id,
            Bill.status != BillStatus.DRAFT,
            Bill.bill_date >= month_start,
        )
    )
    expenses = count(
        select(func.count(Expense.id)).where(
            Expense.tenant_id == tenant_id, Expense.expense_date >= month_start
        )
    )
    return Usage(
        companies=count(
            select(func.count(Company.id)).where(Company.tenant_id == tenant_id, Company.is_active)
        ),
        members=int(
            session.scalar(
                select(func.count(Membership.id)).where(Membership.tenant_id == tenant_id)
            )
            or 0
        ),
        documents_this_month=invoices + bills + expenses,
        ai_calls_this_month=count(
            select(func.count(AiRun.id)).where(
                AiRun.tenant_id == tenant_id, AiRun.created_at >= month_start_time
            )
        ),
    )


def _over(limit: int | None, used: int) -> bool:
    return limit is not None and used >= limit


def _refuse(plan: Plan, what: str) -> HTTPException:
    return HTTPException(
        status.HTTP_402_PAYMENT_REQUIRED,
        f"The {plan.name} plan allows {what}. Ask whoever runs this service for a larger plan.",
    )


def check_can_add_company(session: Session, tenant: Tenant) -> None:
    plan = entitlements(session, tenant).plan
    if _over(plan.max_companies, usage(session, tenant.id).companies):
        raise _refuse(plan, f"{plan.max_companies} companies")


def check_can_add_member(session: Session, tenant: Tenant) -> None:
    """Members and invitations still open count together, so a limit cannot be passed by
    inviting many people at once.
    """
    plan = entitlements(session, tenant).plan
    if plan.max_members is None:
        return
    waiting = session.scalar(
        select(func.count(Invitation.id)).where(
            Invitation.tenant_id == tenant.id,
            Invitation.accepted_at.is_(None),
            Invitation.revoked_at.is_(None),
            Invitation.expires_at > utcnow(),
        )
    )
    if usage(session, tenant.id).members + int(waiting or 0) >= plan.max_members:
        raise _refuse(plan, f"{plan.max_members} members")


def check_can_post_document(session: Session, tenant_id: int) -> None:
    tenant = session.get(Tenant, tenant_id)
    if tenant is None:
        return
    plan = entitlements(session, tenant).plan
    if _over(plan.max_documents_per_month, usage(session, tenant_id).documents_this_month):
        raise _refuse(plan, f"{plan.max_documents_per_month} invoices, bills and expenses a month")


def check_can_call_ai(session: Session, tenant_id: int) -> None:
    tenant = session.get(Tenant, tenant_id)
    if tenant is None:
        return
    found = entitlements(session, tenant)
    if "ai" not in found.features:
        raise HTTPException(
            status.HTTP_402_PAYMENT_REQUIRED,
            f"AI features are not part of the {found.plan.name} plan",
        )
    if _over(found.plan.max_ai_calls_per_month, usage(session, tenant_id).ai_calls_this_month):
        raise _refuse(found.plan, f"{found.plan.max_ai_calls_per_month} AI requests a month")


def check_feature(session: Session, tenant: Tenant, feature: str) -> None:
    found = entitlements(session, tenant)
    if feature not in found.features:
        raise HTTPException(
            status.HTTP_402_PAYMENT_REQUIRED,
            f"{FEATURES[feature]} are not part of the {found.plan.name} plan",
        )
