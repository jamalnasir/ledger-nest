"""Projects, time entries, and turning unbilled time into an invoice."""

from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.ledger.common import Actor, audit
from app.ledger.documents import round_money, tenant_money_places
from app.projects.models import Project, ProjectStatus, TimeEntry
from app.projects.schemas import InvoiceTimeIn, ProjectIn, ProjectOut, TimeEntryIn, TimeEntryOut
from app.purchases.models import Bill, BillKind, BillStatus, Expense, ExpenseStatus
from app.sales import invoices
from app.sales.customers import get_customer
from app.sales.models import Customer, Invoice, InvoiceKind, InvoiceStatus
from app.sales.schemas import InvoiceIn, InvoiceLineIn

ZERO = Decimal(0)


def get_project(session: Session, project_id: int, *, lock: bool = False) -> Project:
    statement = select(Project).where(Project.id == project_id)
    if lock:
        statement = statement.with_for_update()
    project = session.scalar(statement)
    if project is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Project not found")
    return project


def _live_invoices() -> object:
    """Invoices that still stand: time on a deleted or void one is unbilled again."""
    return select(Invoice.id).where(Invoice.status != InvoiceStatus.VOID)


def _figures(session: Session, project_ids: list[int]) -> dict[int | None, dict[str, Decimal]]:
    figures: dict[int | None, dict[str, Decimal]] = {
        project_id: dict.fromkeys(
            ("income", "costs", "hours", "unbilled_hours", "unbilled_amount"), ZERO
        )
        for project_id in project_ids
    }
    if not project_ids:
        return figures
    sale_sign = case((Invoice.kind == InvoiceKind.CREDIT_NOTE, -1), else_=1)
    for project_id, amount in session.execute(
        select(
            Invoice.project_id,
            func.sum(Invoice.subtotal * sale_sign * func.coalesce(Invoice.exchange_rate, 1)),
        )
        .where(Invoice.project_id.in_(project_ids), Invoice.status == InvoiceStatus.POSTED)
        .group_by(Invoice.project_id)
    ):
        figures[project_id]["income"] = Decimal(amount or 0)
    purchase_sign = case((Bill.kind == BillKind.VENDOR_CREDIT, -1), else_=1)
    for project_id, amount in session.execute(
        select(
            Bill.project_id,
            func.sum(Bill.subtotal * purchase_sign * func.coalesce(Bill.exchange_rate, 1)),
        )
        .where(Bill.project_id.in_(project_ids), Bill.status == BillStatus.POSTED)
        .group_by(Bill.project_id)
    ):
        figures[project_id]["costs"] += Decimal(amount or 0)
    for project_id, amount in session.execute(
        select(Expense.project_id, func.sum(Expense.subtotal))
        .where(Expense.project_id.in_(project_ids), Expense.status == ExpenseStatus.POSTED)
        .group_by(Expense.project_id)
    ):
        figures[project_id]["costs"] += Decimal(amount or 0)
    unbilled = TimeEntry.billable & (
        TimeEntry.invoice_id.is_(None) | TimeEntry.invoice_id.not_in(_live_invoices())  # type: ignore[arg-type]
    )
    for project_id, hours, open_hours, open_amount in session.execute(
        select(
            TimeEntry.project_id,
            func.sum(TimeEntry.hours),
            func.sum(case((unbilled, TimeEntry.hours), else_=0)),
            func.sum(case((unbilled, TimeEntry.hours * TimeEntry.rate), else_=0)),
        )
        .where(TimeEntry.project_id.in_(project_ids))
        .group_by(TimeEntry.project_id)
    ):
        figures[project_id]["hours"] = Decimal(hours or 0)
        figures[project_id]["unbilled_hours"] = Decimal(open_hours or 0)
        figures[project_id]["unbilled_amount"] = Decimal(open_amount or 0)
    return figures


def projects_out(session: Session, projects: list[Project]) -> list[ProjectOut]:
    figures = _figures(session, [project.id for project in projects])
    customer_ids = {project.customer_id for project in projects} - {None}
    names = dict(
        session.execute(
            select(Customer.id, Customer.name).where(Customer.id.in_(customer_ids))
        ).all()
    )
    return [
        ProjectOut(
            id=project.id,
            code=project.code,
            name=project.name,
            customer_id=project.customer_id,
            customer_name=names.get(project.customer_id) if project.customer_id else None,
            status=project.status,
            hourly_rate=project.hourly_rate,
            budget=project.budget,
            notes=project.notes,
            profit=figures[project.id]["income"] - figures[project.id]["costs"],
            **figures[project.id],
        )
        for project in projects
    ]


def list_projects(session: Session) -> list[ProjectOut]:
    return projects_out(session, list(session.scalars(select(Project).order_by(Project.code))))


def _set(session: Session, project: Project, body: ProjectIn) -> None:
    existing = session.scalar(select(Project.id).where(Project.code == body.code))
    if existing is not None and existing != project.id:
        raise HTTPException(status.HTTP_409_CONFLICT, f"The code {body.code} is already in use")
    if body.customer_id is not None:
        get_customer(session, body.customer_id)
    project.code, project.name = body.code, body.name
    project.customer_id = body.customer_id
    project.status = body.status
    project.hourly_rate, project.budget = body.hourly_rate, body.budget
    project.notes = body.notes or None


def create_project(session: Session, actor: Actor, body: ProjectIn) -> Project:
    project = Project()
    _set(session, project, body)
    session.add(project)
    session.flush()
    audit(session, actor, "project.created", "project", project.id, {"code": project.code})
    return project


def update_project(session: Session, actor: Actor, project: Project, body: ProjectIn) -> Project:
    _set(session, project, body)
    session.flush()
    audit(session, actor, "project.updated", "project", project.id, {"code": project.code})
    return project


def delete_project(session: Session, actor: Actor, project: Project) -> None:
    for column in (Invoice.project_id, Bill.project_id, Expense.project_id, TimeEntry.project_id):
        if session.scalar(select(column).where(column == project.id).limit(1)) is not None:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "This project has time or documents on it. Close it instead of deleting it.",
            )
    audit(session, actor, "project.deleted", "project", project.id, {"code": project.code})
    session.delete(project)


# --- Time ----------------------------------------------------------------------------


def _billed(session: Session, entry: TimeEntry) -> bool:
    if entry.invoice_id is None:
        return False
    invoice = session.scalar(select(Invoice).where(Invoice.id == entry.invoice_id))
    return invoice is not None and invoice.status is not InvoiceStatus.VOID


def to_entry_out(session: Session, entry: TimeEntry) -> TimeEntryOut:
    return TimeEntryOut(
        id=entry.id,
        project_id=entry.project_id,
        entry_date=entry.entry_date,
        person=entry.person,
        hours=entry.hours,
        description=entry.description,
        billable=entry.billable,
        rate=entry.rate,
        amount=entry.hours * entry.rate if entry.billable else ZERO,
        invoice_id=entry.invoice_id if _billed(session, entry) else None,
    )


def list_time(session: Session, project: Project) -> list[TimeEntryOut]:
    entries = session.scalars(
        select(TimeEntry)
        .where(TimeEntry.project_id == project.id)
        .order_by(TimeEntry.entry_date.desc(), TimeEntry.id.desc())
        .limit(500)
    )
    return [to_entry_out(session, entry) for entry in entries]


def add_time(session: Session, actor: Actor, project: Project, body: TimeEntryIn) -> TimeEntry:
    if project.status is ProjectStatus.CLOSED:
        raise HTTPException(status.HTTP_409_CONFLICT, "This project is closed")
    entry = TimeEntry(
        project_id=project.id,
        entry_date=body.entry_date,
        person=body.person,
        hours=body.hours,
        description=body.description or None,
        billable=body.billable,
        rate=body.rate if body.rate is not None else (project.hourly_rate or ZERO),
        created_by_id=actor.user_id,
    )
    session.add(entry)
    session.flush()
    return entry


def delete_time(session: Session, project: Project, entry_id: int) -> None:
    entry = session.scalar(
        select(TimeEntry).where(TimeEntry.id == entry_id, TimeEntry.project_id == project.id)
    )
    if entry is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Time entry not found")
    if _billed(session, entry):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This time is on an invoice, so it cannot be removed"
        )
    session.delete(entry)
    session.flush()


def invoice_time(session: Session, actor: Actor, project: Project, body: InvoiceTimeIn) -> Invoice:
    """Makes a draft invoice for the project's customer from its unbilled time."""
    if project.customer_id is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Choose the project's customer before invoicing its time"
        )
    statement = (
        select(TimeEntry)
        .where(
            TimeEntry.project_id == project.id,
            TimeEntry.billable,
            TimeEntry.rate > 0,
            TimeEntry.invoice_id.is_(None) | TimeEntry.invoice_id.not_in(_live_invoices()),  # type: ignore[arg-type]
        )
        .order_by(TimeEntry.entry_date, TimeEntry.id)
        .with_for_update()
    )
    if body.up_to is not None:
        statement = statement.where(TimeEntry.entry_date <= body.up_to)
    entries = list(session.scalars(statement))
    if not entries:
        raise HTTPException(status.HTTP_409_CONFLICT, "There is no unbilled time to invoice")
    if len(entries) > 200:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "There are more than 200 entries. Invoice them in parts, with a date to stop at.",
        )
    places = tenant_money_places(session, actor.tenant_id)
    invoice = invoices.create_draft(
        session,
        actor,
        InvoiceIn(
            customer_id=project.customer_id,
            invoice_date=body.invoice_date,
            reference=project.code[:100],
            project_id=project.id,
            lines=[
                InvoiceLineIn(
                    description=(
                        f"{entry.entry_date:%d %b %Y} {entry.person}"
                        + (f": {entry.description}" if entry.description else "")
                    )[:255],
                    quantity=entry.hours,
                    unit_price=round_money(entry.rate, max(places, 2)),
                    account_id=body.account_id,
                )
                for entry in entries
            ],
        ),
    )
    for entry in entries:
        entry.invoice_id = invoice.id
    session.flush()
    audit(
        session,
        actor,
        "project.time_invoiced",
        "project",
        project.id,
        {"code": project.code, "invoice_id": invoice.id, "entries": len(entries)},
    )
    return invoice
