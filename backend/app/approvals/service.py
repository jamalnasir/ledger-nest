"""Asking for approval, deciding, and checking it before a document is posted."""

import logging
from dataclasses import dataclass
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.approvals.models import KINDS, ApprovalRequest, ApprovalRule, RequestStatus
from app.approvals.schemas import ApprovalStatusOut, RequestOut, RuleIn, RuleOut
from app.auth.models import User
from app.core import mail
from app.core.db import utcnow_seconds
from app.ledger.common import Actor, audit
from app.ledger.documents import tenant_money_places
from app.ledger.exchange import to_base
from app.tenancy.companies import active_company
from app.tenancy.context import require_company_id, require_tenant_id
from app.tenancy.models import Membership, MembershipCompany, Role

logger = logging.getLogger(__name__)
ZERO = Decimal(0)


@dataclass(frozen=True)
class Subject:
    """A document as approval sees it: what it comes to, and what to call it."""

    kind: str
    document_id: int
    amount: Decimal
    summary: str
    is_draft: bool


def _rule(session: Session, kind: str) -> ApprovalRule | None:
    return session.scalar(
        select(ApprovalRule).where(ApprovalRule.kind == kind, ApprovalRule.is_active)
    )


def _latest(session: Session, kind: str, document_id: int) -> ApprovalRequest | None:
    return session.scalar(
        select(ApprovalRequest)
        .where(ApprovalRequest.kind == kind, ApprovalRequest.document_id == document_id)
        .order_by(ApprovalRequest.id.desc())
        .limit(1)
    )


def check_approved(session: Session, kind: str, document_id: int, amount: Decimal) -> None:
    """Refuses to post a document that a rule covers until it has been approved.

    An approval is for the amount it was asked for: a draft changed afterwards needs
    a new one.
    """
    rule = _rule(session, kind)
    if rule is None or amount < rule.min_amount:
        return
    request = _latest(session, kind, document_id)
    if (
        request is not None
        and request.status is RequestStatus.APPROVED
        and request.amount == amount
    ):
        return
    currency = active_company(session).base_currency
    noun = KINDS[kind]
    if request is not None and request.status is RequestStatus.PENDING:
        reason = "Approval has been asked for and is still waiting."
    elif request is not None and request.status is RequestStatus.REJECTED:
        reason = "The last request for approval was rejected."
    elif request is not None:
        reason = "It has changed since it was approved, so it needs approving again."
    else:
        reason = "Save it as a draft and ask for approval."
    raise HTTPException(
        status.HTTP_409_CONFLICT,
        f"A {noun} of {currency} {rule.min_amount:,.2f} or more needs approval before it is "
        f"posted. {reason}",
    )


def subject(session: Session, kind: str, document_id: int) -> Subject:
    """Loads the document a request is about."""
    # Imported here: those modules call `check_approved` above.
    from app.ledger.models import EntryStatus, JournalEntry  # noqa: PLC0415
    from app.payroll.models import PayrollRun, PayrollStatus  # noqa: PLC0415
    from app.purchases.models import Bill, BillStatus, Vendor  # noqa: PLC0415
    from app.sales.models import Customer, Invoice, InvoiceStatus  # noqa: PLC0415

    places = tenant_money_places(session)
    missing = HTTPException(status.HTTP_404_NOT_FOUND, "That document was not found")
    if kind in ("invoice", "credit_note"):
        invoice = session.scalar(select(Invoice).where(Invoice.id == document_id))
        if invoice is None or invoice.kind.value != kind:
            raise missing
        name = session.scalar(select(Customer.name).where(Customer.id == invoice.customer_id))
        return Subject(
            kind,
            document_id,
            to_base(invoice.total, invoice.exchange_rate, places),
            f"{name}, {invoice.invoice_date:%d %b %Y}",
            invoice.status is InvoiceStatus.DRAFT,
        )
    if kind in ("bill", "vendor_credit"):
        bill = session.scalar(select(Bill).where(Bill.id == document_id))
        if bill is None or bill.kind.value != kind:
            raise missing
        name = session.scalar(select(Vendor.name).where(Vendor.id == bill.vendor_id))
        return Subject(
            kind,
            document_id,
            to_base(bill.total, bill.exchange_rate, places),
            f"{name}, {bill.bill_date:%d %b %Y}",
            bill.status is BillStatus.DRAFT,
        )
    if kind == "journal_entry":
        entry = session.scalar(select(JournalEntry).where(JournalEntry.id == document_id))
        if entry is None:
            raise missing
        total = sum((line.debit for line in entry.lines), ZERO)
        return Subject(
            kind, document_id, total, entry.description[:255], entry.status is EntryStatus.DRAFT
        )
    if kind == "payroll":
        run = session.scalar(select(PayrollRun).where(PayrollRun.id == document_id))
        if run is None:
            raise missing
        return Subject(
            kind,
            document_id,
            run.gross + run.employer_cost,
            f"{run.period_start:%d %b %Y} to {run.period_end:%d %b %Y}",
            run.status is PayrollStatus.DRAFT,
        )
    raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"Unknown kind of document: {kind}")


# --- Rules ---------------------------------------------------------------------------


def list_rules(session: Session) -> list[RuleOut]:
    rules = {rule.kind: rule for rule in session.scalars(select(ApprovalRule))}
    return [
        RuleOut(
            kind=kind,
            label=label,
            min_amount=rules[kind].min_amount if kind in rules else ZERO,
            approver_role=rules[kind].approver_role if kind in rules else Role.ADMIN,
            is_active=rules[kind].is_active if kind in rules else False,
            exists=kind in rules,
        )
        for kind, label in KINDS.items()
    ]


def save_rule(session: Session, actor: Actor, body: RuleIn) -> None:
    rule = session.scalar(select(ApprovalRule).where(ApprovalRule.kind == body.kind))
    if rule is None:
        rule = ApprovalRule(kind=body.kind)
        session.add(rule)
    rule.min_amount = body.min_amount
    rule.approver_role = body.approver_role
    rule.is_active = body.is_active
    session.flush()
    audit(
        session,
        actor,
        "approval_rule.saved",
        "approval_rule",
        rule.id,
        body.model_dump(mode="json"),
    )


# --- Telling people ------------------------------------------------------------------


def _send(to: str, subject: str, paragraphs: list[str]) -> None:
    """Sends a notice. A notice that cannot be sent never stops the approval itself."""
    try:
        mail.send(mail.Email(to=to, subject=subject, body="\n\n".join(paragraphs) + "\n"))
    except Exception:
        logger.exception("An approval notice could not be sent")


def _approvers(session: Session, needed: Role, except_user_id: int | None) -> list[User]:
    """The members who may decide: the role or a higher one, working in this company."""
    tenant_id, company_id = require_tenant_id(session), require_company_id(session)
    rows = session.execute(
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(Membership.tenant_id == tenant_id, Membership.custom_role_id.is_(None))
    ).all()
    found = []
    for membership, user in rows:
        if not membership.role.at_least(needed) or user.id == except_user_id or not user.is_active:
            continue
        limited_to = set(
            session.scalars(
                select(MembershipCompany.company_id).where(
                    MembershipCompany.membership_id == membership.id
                )
            )
        )
        if not limited_to or company_id in limited_to:
            found.append(user)
    return found


def _notify_approvers(session: Session, request: ApprovalRequest, rule: ApprovalRule) -> None:
    company = active_company(session)
    asked_by = _names(session, {request.requested_by_id}).get(request.requested_by_id or 0)
    noun = KINDS[request.kind]
    for user in _approvers(session, rule.approver_role, request.requested_by_id):
        paragraphs = [
            f"Hello {user.full_name},",
            f"{asked_by or 'Someone'} asks you to approve a {noun} for {company.name}: "
            f"{request.summary}, {company.base_currency} {request.amount:,.2f}.",
        ]
        if request.note:
            paragraphs.append(f"Their note: {request.note}")
        paragraphs.append(f"Approve or reject it here:\n{mail.link('/approvals')}")
        _send(user.email, f"Approval needed: {noun} for {company.name}", paragraphs)


def _notify_requester(session: Session, request: ApprovalRequest) -> None:
    if request.requested_by_id is None:
        return
    asker = session.scalar(select(User).where(User.id == request.requested_by_id))
    if asker is None or not asker.is_active:
        return
    decided_by = _names(session, {request.decided_by_id}).get(request.decided_by_id or 0)
    noun = KINDS[request.kind]
    outcome = "approved" if request.status is RequestStatus.APPROVED else "rejected"
    paragraphs = [
        f"Hello {asker.full_name},",
        f"{decided_by or 'Someone'} {outcome} the {noun} you asked about: {request.summary}.",
    ]
    if request.decision_note:
        paragraphs.append(f"Their note: {request.decision_note}")
    if request.status is RequestStatus.APPROVED:
        paragraphs.append("You can post it now.")
    _send(asker.email, f"Your {noun} was {outcome}", paragraphs)


# --- Requests ------------------------------------------------------------------------


def _names(session: Session, user_ids: set[int | None]) -> dict[int, str]:
    wanted = {user_id for user_id in user_ids if user_id is not None}
    if not wanted:
        return {}
    rows = session.execute(select(User.id, User.full_name).where(User.id.in_(wanted)))
    return dict(rows.all())


def _may_decide(
    session: Session, request: ApprovalRequest, role: Role, user_id: int | None
) -> bool:
    rule = _rule(session, request.kind)
    needed = rule.approver_role if rule is not None else Role.ADMIN
    return (
        request.status is RequestStatus.PENDING
        and role.at_least(needed)
        and request.requested_by_id != user_id
    )


def requests_out(
    session: Session, requests: list[ApprovalRequest], role: Role, user_id: int | None
) -> list[RequestOut]:
    names = _names(
        session,
        {r.requested_by_id for r in requests} | {r.decided_by_id for r in requests},
    )
    return [
        RequestOut(
            id=request.id,
            kind=request.kind,
            label=KINDS.get(request.kind, request.kind),
            document_id=request.document_id,
            amount=request.amount,
            summary=request.summary,
            status=request.status,
            note=request.note,
            requested_by=names.get(request.requested_by_id) if request.requested_by_id else None,
            requested_at=request.requested_at,
            decided_by=names.get(request.decided_by_id) if request.decided_by_id else None,
            decided_at=request.decided_at,
            decision_note=request.decision_note,
            can_decide=_may_decide(session, request, role, user_id),
        )
        for request in requests
    ]


def list_requests(
    session: Session, role: Role, user_id: int | None, *, pending_only: bool
) -> list[RequestOut]:
    statement = select(ApprovalRequest).order_by(ApprovalRequest.id.desc()).limit(200)
    if pending_only:
        statement = statement.where(ApprovalRequest.status == RequestStatus.PENDING)
    return requests_out(session, list(session.scalars(statement)), role, user_id)


def status_of(
    session: Session, kind: str, document_id: int, role: Role, user_id: int | None
) -> ApprovalStatusOut:
    found = subject(session, kind, document_id)
    rule = _rule(session, kind)
    required = rule is not None and found.amount >= rule.min_amount
    request = _latest(session, kind, document_id)
    return ApprovalStatusOut(
        required=required,
        approver_role=rule.approver_role if rule is not None and required else None,
        request=requests_out(session, [request], role, user_id)[0] if request else None,
        approved=not required
        or (
            request is not None
            and request.status is RequestStatus.APPROVED
            and request.amount == found.amount
        ),
    )


def ask(
    session: Session, actor: Actor, kind: str, document_id: int, note: str | None
) -> ApprovalRequest:
    """Asks for a draft to be approved. An earlier request that is still waiting is replaced."""
    found = subject(session, kind, document_id)
    if not found.is_draft:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only a draft needs approval")
    rule = _rule(session, kind)
    if rule is None or found.amount < rule.min_amount:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"This {KINDS[kind]} does not need approval: post it"
        )
    previous = _latest(session, kind, document_id)
    if previous is not None and previous.status is RequestStatus.PENDING:
        previous.status = RequestStatus.REJECTED
        previous.decision_note = "Replaced by a newer request"
        previous.decided_at = utcnow_seconds()
    request = ApprovalRequest(
        kind=kind,
        document_id=document_id,
        amount=found.amount,
        summary=found.summary,
        note=note or None,
        requested_by_id=actor.user_id,
    )
    session.add(request)
    session.flush()
    audit(
        session,
        actor,
        "approval.requested",
        "approval_request",
        request.id,
        {"kind": kind, "document_id": document_id, "amount": f"{found.amount:.4f}"},
    )
    _notify_approvers(session, request, rule)
    return request


def get_request(session: Session, request_id: int) -> ApprovalRequest:
    request = session.scalar(
        select(ApprovalRequest).where(ApprovalRequest.id == request_id).with_for_update()
    )
    if request is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Request not found")
    return request


def decide(
    session: Session,
    actor: Actor,
    request: ApprovalRequest,
    role: Role,
    *,
    approve: bool,
    note: str | None,
) -> ApprovalRequest:
    """Approves or rejects a request. Nobody decides on their own request."""
    if request.status is not RequestStatus.PENDING:
        raise HTTPException(status.HTTP_409_CONFLICT, "This request has already been decided")
    if request.requested_by_id == actor.user_id:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN, "You asked for this approval, so someone else decides"
        )
    if not _may_decide(session, request, role, actor.user_id):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role does not let you decide this")
    request.status = RequestStatus.APPROVED if approve else RequestStatus.REJECTED
    request.decided_by_id = actor.user_id
    request.decided_at = utcnow_seconds()
    request.decision_note = note or None
    session.flush()
    audit(
        session,
        actor,
        f"approval.{request.status.value}",
        "approval_request",
        request.id,
        {"kind": request.kind, "document_id": request.document_id},
    )
    _notify_requester(session, request)
    return request
