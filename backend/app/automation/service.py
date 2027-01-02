"""Automation rules, and running them."""

import logging
from datetime import date, timedelta
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.automation.models import AutomationMark, AutomationRule, RuleKind
from app.automation.schemas import RecurringConfig, ReminderConfig, RuleIn, RuleOut
from app.core import mail
from app.core.db import get_engine, utcnow, utcnow_seconds
from app.ledger.common import Actor, audit
from app.loans.service import add_months
from app.sales import invoices
from app.sales.models import Customer, Invoice, InvoiceKind, InvoiceStatus
from app.sales.schemas import InvoiceIn, InvoiceLineIn
from app.tenancy.companies import active_company
from app.tenancy.context import bind_tenant
from app.tenancy.scoping import SKIP_TENANT_FILTER

logger = logging.getLogger(__name__)
ZERO = Decimal(0)
# A recurring rule that fell far behind catches up this many copies in one run, no more.
MAX_COPIES = 24


def get_rule(session: Session, rule_id: int, *, lock: bool = False) -> AutomationRule:
    statement = select(AutomationRule).where(AutomationRule.id == rule_id)
    if lock:
        statement = statement.with_for_update()
    rule = session.scalar(statement)
    if rule is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Rule not found")
    return rule


def to_out(rule: AutomationRule) -> RuleOut:
    return RuleOut.model_validate(rule, from_attributes=True)


def list_rules(session: Session) -> list[RuleOut]:
    return [
        to_out(rule)
        for rule in session.scalars(select(AutomationRule).order_by(AutomationRule.name))
    ]


def _set(session: Session, rule: AutomationRule, body: RuleIn) -> None:
    existing = session.scalar(select(AutomationRule.id).where(AutomationRule.name == body.name))
    if existing is not None and existing != rule.id:
        raise HTTPException(status.HTTP_409_CONFLICT, f"There is already a rule named {body.name}")
    if isinstance(body.config, RecurringConfig):
        source = session.scalar(select(Invoice).where(Invoice.id == body.config.source_invoice_id))
        if source is None or source.kind is not InvoiceKind.INVOICE:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose an invoice to make copies of"
            )
    rule.name = body.name
    rule.kind = RuleKind(body.config.kind)
    rule.is_active = body.is_active
    rule.config = body.config.model_dump(mode="json")


def create_rule(session: Session, actor: Actor, body: RuleIn) -> AutomationRule:
    rule = AutomationRule()
    _set(session, rule, body)
    session.add(rule)
    session.flush()
    audit(session, actor, "automation.created", "automation_rule", rule.id, {"name": rule.name})
    return rule


def update_rule(
    session: Session, actor: Actor, rule: AutomationRule, body: RuleIn
) -> AutomationRule:
    if RuleKind(body.config.kind) is not rule.kind:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "The kind of a rule cannot change. Make a new rule.",
        )
    _set(session, rule, body)
    session.flush()
    audit(session, actor, "automation.updated", "automation_rule", rule.id, {"name": rule.name})
    return rule


def delete_rule(session: Session, actor: Actor, rule: AutomationRule) -> None:
    audit(session, actor, "automation.deleted", "automation_rule", rule.id, {"name": rule.name})
    session.delete(rule)


# --- Running -------------------------------------------------------------------------


def _remind(session: Session, rule: AutomationRule, today: date) -> str:
    """Emails each customer with an invoice overdue long enough, once per invoice until
    the rule's waiting time has passed.
    """
    config = ReminderConfig.model_validate(rule.config)
    company = active_company(session)
    organisation = company.legal_name or company.name
    due_by = today - timedelta(days=config.days_overdue)
    candidates = list(
        session.scalars(
            select(Invoice).where(
                Invoice.kind == InvoiceKind.INVOICE,
                Invoice.status == InvoiceStatus.POSTED,
                Invoice.due_date <= due_by,
            )
        )
    )
    ids = [invoice.id for invoice in candidates]
    paid = invoices.paid_amounts(session, ids)
    credited = invoices.credited_amounts(session, ids)
    recent = set(
        session.scalars(
            select(AutomationMark.subject_id).where(
                AutomationMark.rule_id == rule.id,
                AutomationMark.marked_on > today - timedelta(days=config.repeat_days),
            )
        )
    )
    sent = skipped = 0
    for invoice in candidates:
        owed = invoice.total - paid.get(invoice.id, ZERO) - credited.get(invoice.id, ZERO)
        if owed <= 0 or invoice.id in recent:
            continue
        customer = session.scalars(select(Customer).where(Customer.id == invoice.customer_id)).one()
        if not customer.email:
            skipped += 1
            continue
        currency = invoice.currency or company.base_currency
        label = invoices.invoice_label(invoice)
        paragraphs = [f"Hello {customer.name},"]
        if config.message:
            paragraphs.append(config.message)
        paragraphs.append(
            f"Invoice {label} for {currency} {invoice.total:,.2f} was due on "
            f"{invoice.due_date:%d %B %Y}. {currency} {owed:,.2f} is still to pay."
        )
        paragraphs.append(f"Thank you,\n{organisation}")
        mail.send(
            mail.Email(
                to=customer.email,
                subject=f"Reminder: invoice {label} from {organisation}",
                body="\n\n".join(paragraphs) + "\n",
            )
        )
        session.add(AutomationMark(rule_id=rule.id, subject_id=invoice.id, marked_on=today))
        sent += 1
    result = f"Sent {sent} reminder{'s' if sent != 1 else ''}."
    if skipped:
        noun = "invoices are" if skipped != 1 else "invoice is"
        result += f" {skipped} overdue {noun} for a customer with no email address."
    return result


def _step(day: date, frequency: str) -> date:
    if frequency == "weekly":
        return day + timedelta(days=7)
    return add_months(day, {"monthly": 1, "quarterly": 3, "yearly": 12}[frequency])


def _recur(session: Session, actor: Actor, rule: AutomationRule, today: date) -> str:
    """Makes the copies of an invoice that have fallen due, and moves the next date on."""
    config = RecurringConfig.model_validate(rule.config)
    source = session.scalar(select(Invoice).where(Invoice.id == config.source_invoice_id))
    if source is None:
        rule.is_active = False
        return "The invoice to copy no longer exists, so the rule was switched off."
    made = drafts = 0
    next_date = config.next_date
    while next_date <= today and made < MAX_COPIES:
        if config.end_date is not None and next_date > config.end_date:
            break
        copy = invoices.create_draft(
            session,
            actor,
            InvoiceIn(
                customer_id=source.customer_id,
                invoice_date=next_date,
                reference=source.reference,
                notes=source.notes,
                branch_id=source.branch_id,
                department_id=source.department_id,
                project_id=source.project_id,
                prices_include_tax=source.prices_include_tax,
                currency=source.currency,
                exchange_rate=source.exchange_rate,
                lines=[
                    InvoiceLineIn(
                        description=line.description,
                        quantity=line.quantity,
                        unit_price=line.unit_price,
                        account_id=line.account_id,
                        tax_rate_id=line.tax_rate_id,
                        item_id=line.item_id,
                        warehouse_id=line.warehouse_id,
                    )
                    for line in source.lines
                ],
            ),
        )
        made += 1
        if config.post:
            # A copy that cannot be posted (a closed period, not enough stock, an approval
            # it needs) stays a draft for someone to look at.
            try:
                with session.begin_nested():
                    invoices.post_invoice(session, actor, copy)
            except HTTPException as error:
                drafts += 1
                logger.info("Recurring invoice left as a draft: %s", error.detail)
        next_date = _step(next_date, config.frequency)
    config.next_date = next_date
    if config.end_date is not None and next_date > config.end_date:
        rule.is_active = False
    rule.config = config.model_dump(mode="json")
    if made == 0:
        return f"Nothing is due until {next_date:%d %B %Y}."
    kept = made if not config.post else drafts
    result = f"Made {made} invoice{'s' if made != 1 else ''}"
    if config.post:
        result += f", posted {made - drafts}"
    return result + (f"; {kept} left as a draft to check." if kept else ".")


def run_rule(
    session: Session, actor: Actor, rule: AutomationRule, today: date | None = None
) -> str:
    """Runs one rule now and records what it did."""
    today = today or utcnow().date()
    if rule.kind is RuleKind.INVOICE_REMINDER:
        result = _remind(session, rule, today)
    else:
        result = _recur(session, actor, rule, today)
    rule.last_run_at = utcnow_seconds()
    rule.last_result = result[:500]
    session.flush()
    return result


def run_all_due() -> int:
    """Runs every active rule of every company. Called by the worker once a day."""
    ran = 0
    with Session(get_engine()) as session:
        rows = session.execute(
            select(AutomationRule.tenant_id, AutomationRule.company_id, AutomationRule.id)
            .where(AutomationRule.is_active)
            .execution_options(**{SKIP_TENANT_FILTER: True})
        ).all()
    for tenant_id, company_id, rule_id in rows:
        with Session(get_engine(), expire_on_commit=False) as session:
            bind_tenant(session, tenant_id, company_id)
            try:
                rule = get_rule(session, rule_id, lock=True)
                run_rule(session, Actor(tenant_id=tenant_id, company_id=company_id), rule)
                session.commit()
                ran += 1
            except Exception:
                session.rollback()
                logger.exception("Automation rule %s failed", rule_id)
    return ran
