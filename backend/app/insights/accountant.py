"""One screen for someone who looks after several organisations: each with what needs
attention. It reads only organisations the person is already a member of.
"""

from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.approvals.models import ApprovalRequest, RequestStatus
from app.auth.models import User
from app.insights.schemas import ClientOut
from app.ledger.models import EntryStatus, JournalEntry
from app.reports.dashboard import dashboard
from app.tenancy.context import tenant_context
from app.tenancy.deps import allowed_company_ids
from app.tenancy.models import Company, Membership, Tenant

ZERO = Decimal(0)


def clients(session: Session, user: User, today: date) -> list[ClientOut]:
    """Every organisation the user belongs to, with the figures of the companies they
    may work in added together.
    """
    memberships = session.execute(
        select(Membership, Tenant)
        .join(Tenant, Tenant.id == Membership.tenant_id)
        .where(Membership.user_id == user.id, Tenant.is_active)
        .order_by(Tenant.name)
    ).all()
    rows = []
    for membership, tenant in memberships:
        allowed = allowed_company_ids(session, membership.id)
        with tenant_context(tenant.id):
            company_ids = [
                company_id
                for company_id in session.scalars(select(Company.id).order_by(Company.id))
                if not allowed or company_id in allowed
            ]
        cash = receivable = payable = ZERO
        drafts = unmatched = pending = 0
        last: date | None = None
        for company_id in company_ids:
            with tenant_context(tenant.id, company_id):
                figures = dashboard(session, today)
                cash += figures.cash
                receivable += figures.receivables_overdue
                payable += figures.payables_overdue
                drafts += figures.draft_invoices + figures.draft_bills + figures.draft_entries
                unmatched += figures.unmatched_statement_lines
                pending += (
                    session.scalar(
                        select(func.count(ApprovalRequest.id)).where(
                            ApprovalRequest.status == RequestStatus.PENDING
                        )
                    )
                    or 0
                )
                newest = session.scalar(
                    select(func.max(JournalEntry.entry_date)).where(
                        JournalEntry.status == EntryStatus.POSTED
                    )
                )
                if newest is not None and (last is None or newest > last):
                    last = newest
        rows.append(
            ClientOut(
                organisation_id=tenant.id,
                organisation_name=tenant.name,
                role=membership.role.value,
                companies=len(company_ids),
                currency=tenant.base_currency,
                cash=cash,
                receivables_overdue=receivable,
                payables_overdue=payable,
                drafts=drafts,
                unmatched_bank_lines=unmatched,
                pending_approvals=pending,
                last_entry_date=last,
            )
        )
    return rows
