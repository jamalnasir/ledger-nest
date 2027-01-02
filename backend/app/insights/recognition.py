"""Revenue recognition schedules: deferring income and releasing it month by month."""

from datetime import date
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.assets.service import _months, month_end
from app.insights.models import RevenueEntry, RevenueSchedule, ScheduleStatus
from app.insights.schemas import RecogniseOut, ScheduleIn, ScheduleOut
from app.ledger import journals
from app.ledger.accounts import has_children
from app.ledger.common import Actor, audit
from app.ledger.documents import round_money, tenant_money_places
from app.ledger.exchange import to_base
from app.ledger.models import Account, AccountType, JournalEntry, JournalLine
from app.sales.invoices import invoice_label
from app.sales.models import Customer, Invoice, InvoiceKind, InvoiceStatus

SOURCE_TYPE = "revenue_recognition"
ZERO = Decimal(0)


def get_schedule(session: Session, schedule_id: int, *, lock: bool = False) -> RevenueSchedule:
    statement = select(RevenueSchedule).where(RevenueSchedule.id == schedule_id)
    if lock:
        statement = statement.with_for_update()
    schedule = session.scalar(statement)
    if schedule is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Schedule not found")
    return schedule


def schedules_out(session: Session, schedules: list[RevenueSchedule]) -> list[ScheduleOut]:
    invoices = {
        invoice.id: invoice
        for invoice in session.scalars(
            select(Invoice).where(Invoice.id.in_([s.invoice_id for s in schedules]))
        )
    }
    names = dict(
        session.execute(
            select(Customer.id, Customer.name).where(
                Customer.id.in_([invoice.customer_id for invoice in invoices.values()])
            )
        ).all()
    )
    return [
        ScheduleOut(
            id=schedule.id,
            invoice_id=schedule.invoice_id,
            invoice_number=invoice_label(invoices[schedule.invoice_id]),
            customer_name=names[invoices[schedule.invoice_id].customer_id],
            description=schedule.description,
            amount=schedule.amount,
            income_account_id=schedule.income_account_id,
            deferred_account_id=schedule.deferred_account_id,
            start_date=schedule.start_date,
            months=schedule.months,
            status=schedule.status,
            recognised=schedule.recognised,
            deferred=(
                ZERO
                if schedule.status is ScheduleStatus.CANCELLED
                else schedule.amount - schedule.recognised
            ),
            recognised_through=schedule.recognised_through,
        )
        for schedule in schedules
    ]


def list_schedules(session: Session) -> list[ScheduleOut]:
    schedules = session.scalars(
        select(RevenueSchedule).order_by(RevenueSchedule.id.desc()).limit(500)
    )
    return schedules_out(session, list(schedules))


def _entry(
    session: Session,
    actor: Actor,
    schedule: RevenueSchedule,
    on: date,
    description: str,
    amount: Decimal,
    *,
    release: bool,
) -> JournalEntry:
    """Moves `amount` from income to deferred revenue, or back when it is released."""
    debit, credit = (
        (schedule.deferred_account_id, schedule.income_account_id)
        if release
        else (schedule.income_account_id, schedule.deferred_account_id)
    )
    entry = JournalEntry(
        entry_date=on,
        description=description[:500],
        source_type=SOURCE_TYPE,
        source_id=schedule.id,
        created_by_id=actor.user_id,
        lines=[
            JournalLine(line_no=1, account_id=debit, debit=amount),
            JournalLine(line_no=2, account_id=credit, credit=amount),
        ],
    )
    session.add(entry)
    session.flush()
    journals.post_entry(session, actor, entry)
    return entry


def create_schedule(session: Session, actor: Actor, body: ScheduleIn) -> RevenueSchedule:
    """Holds back part of a posted invoice's income, to be earned over the months given."""
    invoice = session.scalar(select(Invoice).where(Invoice.id == body.invoice_id))
    if (
        invoice is None
        or invoice.kind is not InvoiceKind.INVOICE
        or invoice.status is not InvoiceStatus.POSTED
    ):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose a posted invoice")
    places = tenant_money_places(session, actor.tenant_id)
    on_account = sum(
        (
            to_base(line.amount, invoice.exchange_rate, places)
            for line in invoice.lines
            if line.account_id == body.income_account_id
        ),
        ZERO,
    )
    if not on_account:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "The invoice has no income on that account"
        )
    held = session.scalar(
        select(func.coalesce(func.sum(RevenueSchedule.amount), 0)).where(
            RevenueSchedule.invoice_id == invoice.id,
            RevenueSchedule.income_account_id == body.income_account_id,
            RevenueSchedule.status != ScheduleStatus.CANCELLED,
        )
    )
    if body.amount > on_account - Decimal(held or 0):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"Only {on_account - Decimal(held or 0):.2f} of this invoice's income on that "
            "account is not already on a schedule",
        )
    deferred = session.scalar(select(Account).where(Account.id == body.deferred_account_id))
    if deferred is None or deferred.type is not AccountType.LIABILITY:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Income held back sits in a liability account, such as deferred revenue",
        )
    if not deferred.is_active or has_children(session, deferred.id):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Choose an active account with no accounts under it",
        )
    label = invoice_label(invoice)
    schedule = RevenueSchedule(
        invoice_id=invoice.id,
        description=body.description or f"Invoice {label}",
        amount=body.amount,
        income_account_id=body.income_account_id,
        deferred_account_id=deferred.id,
        start_date=body.start_date,
        months=body.months,
        created_by_id=actor.user_id,
    )
    session.add(schedule)
    session.flush()
    entry = _entry(
        session,
        actor,
        schedule,
        invoice.invoice_date,
        f"Income of invoice {label} held back to be earned over {body.months} months",
        body.amount,
        release=False,
    )
    schedule.deferral_entry_id = entry.id
    session.flush()
    audit(
        session,
        actor,
        "revenue_schedule.created",
        "revenue_schedule",
        schedule.id,
        {"invoice": label, "amount": f"{body.amount:.4f}", "months": body.months},
    )
    return schedule


def due(schedule: RevenueSchedule, through: date, places: int) -> Decimal:
    """What is still to be recognised to bring a schedule up to the month end `through`."""
    if schedule.status is not ScheduleStatus.ACTIVE or through < month_end(schedule.start_date):
        return ZERO
    elapsed = min(_months(schedule.start_date, through), schedule.months)
    target = round_money(schedule.amount * elapsed / schedule.months, places)
    return max(min(target, schedule.amount) - schedule.recognised, ZERO)


def recognise(session: Session, actor: Actor, period_end: date) -> RecogniseOut:
    """Releases the income every active schedule has earned up to a month end."""
    if period_end != month_end(period_end):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Income is recognised up to the last day of a month",
        )
    places = tenant_money_places(session, actor.tenant_id)
    schedules = session.scalars(
        select(RevenueSchedule)
        .where(RevenueSchedule.status == ScheduleStatus.ACTIVE)
        .order_by(RevenueSchedule.id)
        .with_for_update()
    )
    count, total = 0, ZERO
    for schedule in schedules:
        amount = due(schedule, period_end, places)
        if amount <= 0:
            continue
        entry = _entry(
            session,
            actor,
            schedule,
            period_end,
            f"Income earned to {period_end:%d %B %Y}: {schedule.description}",
            amount,
            release=True,
        )
        schedule.entries.append(
            RevenueEntry(period_end=period_end, amount=amount, journal_entry_id=entry.id)
        )
        schedule.recognised += amount
        schedule.recognised_through = period_end
        if schedule.recognised >= schedule.amount:
            schedule.status = ScheduleStatus.DONE
        count += 1
        total += amount
    if count == 0:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"No income is left to recognise up to {period_end}"
        )
    session.flush()
    audit(
        session,
        actor,
        "revenue.recognised",
        "revenue_schedule",
        0,
        {"period_end": str(period_end), "schedules": count, "amount": f"{total:.4f}"},
    )
    return RecogniseOut(period_end=period_end, schedules=count, amount=total)


def cancel(session: Session, actor: Actor, schedule: RevenueSchedule, on: date) -> RevenueSchedule:
    """Ends a schedule: what is still held back goes to income on the day given."""
    if schedule.status is ScheduleStatus.CANCELLED:
        raise HTTPException(status.HTTP_409_CONFLICT, "This schedule is already cancelled")
    left = schedule.amount - schedule.recognised
    if left > 0:
        _entry(
            session,
            actor,
            schedule,
            on,
            f"Schedule ended, the rest recognised: {schedule.description}",
            left,
            release=True,
        )
        schedule.recognised = schedule.amount
    schedule.status = ScheduleStatus.CANCELLED
    session.flush()
    audit(session, actor, "revenue_schedule.cancelled", "revenue_schedule", schedule.id, None)
    return schedule
