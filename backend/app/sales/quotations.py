"""Quotations: a price offered to a customer, before there is anything to invoice."""

from datetime import date
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import utcnow_seconds
from app.ledger import journals, numbering
from app.ledger.common import Actor, audit
from app.ledger.documents import tenant_money_places
from app.sales import invoices
from app.sales.customers import get_customer
from app.sales.models import (
    Customer,
    Invoice,
    InvoiceKind,
    InvoiceStatus,
    Quotation,
    QuotationLine,
    QuotationStatus,
)
from app.sales.pdf import invoice_pdf
from app.sales.quotation_schemas import QuotationIn, QuotationOut, QuotationSummaryOut
from app.sales.schemas import InvoiceIn, InvoiceLineIn, InvoiceLineOut, InvoiceOut
from app.tenancy.companies import active_company

QUOTATION_SEQUENCE = "quotation"
ZERO = Decimal(0)


def quotation_label(quotation: Quotation) -> str:
    return numbering.label(QUOTATION_SEQUENCE, quotation.number, quotation)


def get_quotation(session: Session, quotation_id: int, *, lock: bool = False) -> Quotation:
    statement = select(Quotation).where(Quotation.id == quotation_id)
    if lock:
        statement = statement.with_for_update()
    quotation = session.scalar(statement)
    if quotation is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Quotation not found")
    return quotation


def _live_invoices(session: Session, quotations: list[Quotation]) -> set[int]:
    """The invoices made from these quotations that still exist and are not void."""
    invoice_ids = [q.invoice_id for q in quotations if q.invoice_id is not None]
    if not invoice_ids:
        return set()
    return set(
        session.scalars(
            select(Invoice.id).where(
                Invoice.id.in_(invoice_ids), Invoice.status != InvoiceStatus.VOID
            )
        )
    )


def _apply(
    session: Session, actor: Actor, quotation: Quotation, body: QuotationIn, *, new: bool
) -> None:
    customer = get_customer(session, body.customer_id)
    if not customer.is_active and (new or quotation.customer_id != customer.id):
        raise HTTPException(status.HTTP_409_CONFLICT, f"{customer.name} is inactive")
    places = tenant_money_places(session, actor.tenant_id)
    # The same checks and amounts as on an invoice, so the quotation turns into one unchanged.
    priced = invoices._build_lines(  # noqa: SLF001
        session, body.lines, places, inclusive=body.prices_include_tax
    )
    lines = [
        QuotationLine(
            line_no=line.line_no,
            description=line.description,
            quantity=line.quantity,
            unit_price=line.unit_price,
            account_id=line.account_id,
            tax_rate_id=line.tax_rate_id,
            item_id=line.item_id,
            tax_percent=line.tax_percent,
            amount=line.amount,
            tax_amount=line.tax_amount,
        )
        for line in priced
    ]
    quotation.customer_id = customer.id
    quotation.quotation_date = body.quotation_date
    quotation.valid_until = body.valid_until
    quotation.reference = body.reference or None
    quotation.notes = body.notes or None
    quotation.prices_include_tax = body.prices_include_tax
    if new:
        session.add(quotation)
    else:
        quotation.lines.clear()
        session.flush()
    quotation.lines.extend(lines)
    quotation.subtotal = sum((line.amount for line in lines), ZERO)
    quotation.tax_total = sum((line.tax_amount for line in lines), ZERO)
    quotation.total = quotation.subtotal + quotation.tax_total
    session.flush()


def create_draft(session: Session, actor: Actor, body: QuotationIn) -> Quotation:
    quotation = Quotation(created_by_id=actor.user_id)
    _apply(session, actor, quotation, body, new=True)
    return quotation


def _require_draft(quotation: Quotation) -> None:
    if quotation.status is not QuotationStatus.DRAFT:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Only a draft quotation can be changed or deleted"
        )


def update_draft(
    session: Session, actor: Actor, quotation: Quotation, body: QuotationIn
) -> Quotation:
    _require_draft(quotation)
    _apply(session, actor, quotation, body, new=False)
    return quotation


def delete_draft(session: Session, quotation: Quotation) -> None:
    _require_draft(quotation)
    session.delete(quotation)


def _audit(
    session: Session, actor: Actor, quotation: Quotation, action: str, **more: object
) -> None:
    audit(
        session,
        actor,
        f"quotation.{action}",
        "quotation",
        quotation.id,
        {"number": quotation_label(quotation), **more},
    )


def send(session: Session, actor: Actor, quotation: Quotation) -> Quotation:
    """Gives a draft the next number: it is now the offer the customer holds, and
    cannot be changed.
    """
    if quotation.status is not QuotationStatus.DRAFT:
        raise HTTPException(status.HTTP_409_CONFLICT, "This quotation is not a draft")
    quotation.number = journals.next_number(session, QUOTATION_SEQUENCE)
    quotation.status = QuotationStatus.SENT
    quotation.sent_at = utcnow_seconds()
    session.flush()
    _audit(session, actor, quotation, "sent", total=f"{quotation.total:.4f}")
    return quotation


def answer(session: Session, actor: Actor, quotation: Quotation, *, accepted: bool) -> Quotation:
    """Records the customer's answer. It can be changed until there is an invoice."""
    open_statuses = (QuotationStatus.SENT, QuotationStatus.ACCEPTED, QuotationStatus.DECLINED)
    if quotation.status not in open_statuses:
        raise HTTPException(status.HTTP_409_CONFLICT, "Send the quotation first")
    if _live_invoices(session, [quotation]):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "An invoice was already made from this quotation"
        )
    quotation.status = QuotationStatus.ACCEPTED if accepted else QuotationStatus.DECLINED
    session.flush()
    _audit(session, actor, quotation, "accepted" if accepted else "declined")
    return quotation


def convert_to_invoice(session: Session, actor: Actor, quotation: Quotation) -> Invoice:
    """Makes a draft invoice with the quotation's lines. The quotation counts as accepted."""
    if quotation.status not in (QuotationStatus.SENT, QuotationStatus.ACCEPTED):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Only a quotation that is with the customer or accepted can be invoiced",
        )
    if _live_invoices(session, [quotation]):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "An invoice was already made from this quotation"
        )
    today = utcnow_seconds().date()
    label = quotation_label(quotation)
    invoice = invoices.create_draft(
        session,
        actor,
        InvoiceIn(
            customer_id=quotation.customer_id,
            invoice_date=max(today, quotation.quotation_date),
            reference=quotation.reference or label,
            notes=quotation.notes,
            prices_include_tax=quotation.prices_include_tax,
            lines=[
                InvoiceLineIn(
                    description=line.description,
                    quantity=line.quantity,
                    unit_price=line.unit_price,
                    account_id=line.account_id,
                    tax_rate_id=line.tax_rate_id,
                    item_id=line.item_id,
                )
                for line in quotation.lines
            ],
        ),
    )
    quotation.invoice_id = invoice.id
    quotation.status = QuotationStatus.ACCEPTED
    session.flush()
    _audit(session, actor, quotation, "invoiced", invoice_id=invoice.id)
    return invoice


# --- Reading -------------------------------------------------------------------------


def _shown_status(quotation: Quotation, invoiced: bool, today: date) -> str:
    if invoiced:
        return "invoiced"
    expired = quotation.valid_until is not None and quotation.valid_until < today
    if quotation.status is QuotationStatus.SENT and expired:
        return "expired"
    return quotation.status.value


def _summary_fields(
    quotation: Quotation, customer_name: str, invoiced: bool, today: date
) -> dict[str, object]:
    return {
        "id": quotation.id,
        "number": quotation.number,
        "status": _shown_status(quotation, invoiced, today),
        "customer_id": quotation.customer_id,
        "customer_name": customer_name,
        "quotation_date": quotation.quotation_date,
        "valid_until": quotation.valid_until,
        "reference": quotation.reference,
        "prices_include_tax": quotation.prices_include_tax,
        "subtotal": quotation.subtotal,
        "tax_total": quotation.tax_total,
        "total": quotation.total,
        "invoice_id": quotation.invoice_id if invoiced else None,
    }


def _lines_out(quotation: Quotation) -> list[InvoiceLineOut]:
    return [
        InvoiceLineOut(
            id=line.id,
            line_no=line.line_no,
            description=line.description,
            quantity=line.quantity,
            unit_price=line.unit_price,
            account_id=line.account_id,
            tax_rate_id=line.tax_rate_id,
            item_id=line.item_id,
            tax_percent=line.tax_percent,
            amount=line.amount,
            tax_amount=line.tax_amount,
        )
        for line in quotation.lines
    ]


def to_quotation_out(session: Session, quotation: Quotation, today: date) -> QuotationOut:
    customer = get_customer(session, quotation.customer_id)
    invoiced = quotation.invoice_id in _live_invoices(session, [quotation])
    return QuotationOut(
        **_summary_fields(quotation, customer.name, invoiced, today),
        notes=quotation.notes,
        created_at=quotation.created_at,
        sent_at=quotation.sent_at,
        lines=_lines_out(quotation),
    )


def list_quotations(
    session: Session, *, customer_id: int | None, today: date, limit: int, offset: int
) -> tuple[list[QuotationSummaryOut], int]:
    """Quotations newest first, with the number that match in total."""
    filters = [] if customer_id is None else [Quotation.customer_id == customer_id]
    total = session.scalar(select(func.count(Quotation.id)).where(*filters)) or 0
    quotations = list(
        session.scalars(
            select(Quotation)
            .where(*filters)
            .order_by(Quotation.quotation_date.desc(), Quotation.id.desc())
            .limit(limit)
            .offset(offset)
        )
    )
    names: dict[int, str] = {}
    if quotations:
        names = dict(
            session.execute(
                select(Customer.id, Customer.name).where(
                    Customer.id.in_({q.customer_id for q in quotations})
                )
            ).all()
        )
    live = _live_invoices(session, quotations)
    items = [
        QuotationSummaryOut(**_summary_fields(q, names[q.customer_id], q.invoice_id in live, today))
        for q in quotations
    ]
    return items, total


def render_pdf(session: Session, quotation: Quotation) -> tuple[str, bytes]:
    """The quotation as a PDF file, laid out like an invoice: its file name and bytes."""
    number = "Draft" if quotation.number is None else quotation_label(quotation)
    # The invoice layout, fed with the quotation's own figures.
    customer = get_customer(session, quotation.customer_id)
    document = InvoiceOut(
        id=quotation.id,
        kind=InvoiceKind.INVOICE,
        number=quotation.number,
        status=InvoiceStatus.DRAFT,
        customer_id=customer.id,
        customer_name=customer.name,
        invoice_date=quotation.quotation_date,
        due_date=quotation.valid_until or quotation.quotation_date,
        reference=quotation.reference,
        branch_id=None,
        department_id=None,
        prices_include_tax=quotation.prices_include_tax,
        subtotal=quotation.subtotal,
        tax_total=quotation.tax_total,
        total=quotation.total,
        amount_paid=ZERO,
        amount_credited=ZERO,
        balance=ZERO,
        notes=quotation.notes,
        journal_entry_id=None,
        created_at=quotation.created_at,
        posted_at=None,
        voided_at=None,
        sent_at=None,
        lines=_lines_out(quotation),
        payments=[],
        credits=[],
    )
    content = invoice_pdf(
        document,
        customer,
        active_company(session),
        number,
        title="Quotation",
        due_label="Valid until" if quotation.valid_until else None,
    )
    return f"{number}.pdf", content
