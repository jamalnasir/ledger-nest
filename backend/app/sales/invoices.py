"""Sales invoices: drafts, posting to the ledger and voiding."""

from collections.abc import Iterable
from datetime import date, timedelta
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import utcnow_seconds
from app.ledger import journals
from app.ledger.common import Actor, audit
from app.ledger.documents import document_label, round_money, tenant_money_places
from app.ledger.models import Account, AccountType, JournalEntry, JournalLine
from app.sales.customers import get_customer
from app.sales.models import (
    Customer,
    CustomerPayment,
    Invoice,
    InvoiceLine,
    InvoiceStatus,
    PaymentAllocation,
    PaymentStatus,
    TaxRate,
)
from app.sales.schemas import (
    InvoiceIn,
    InvoiceLineIn,
    InvoiceLineOut,
    InvoiceOut,
    InvoicePaymentOut,
    InvoiceSummaryOut,
)
from app.sales.settings import receivable_account

INVOICE_SEQUENCE = "invoice"
SOURCE_TYPE = "invoice"


def invoice_label(invoice: Invoice) -> str:
    return document_label("INV", invoice.number)


def get_invoice(session: Session, invoice_id: int, *, lock: bool = False) -> Invoice:
    statement = select(Invoice).where(Invoice.id == invoice_id)
    if lock:
        statement = statement.with_for_update()
    invoice = session.scalar(statement)
    if invoice is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invoice not found")
    return invoice


def paid_amounts(
    session: Session, invoice_ids: Iterable[int] | None = None, *, as_of: date | None = None
) -> dict[int, Decimal]:
    """What has been paid on each invoice, from payments that are not void.

    With `as_of`, only payments dated on or before that day count.
    """
    statement = (
        select(PaymentAllocation.invoice_id, func.sum(PaymentAllocation.amount))
        .join(CustomerPayment, CustomerPayment.id == PaymentAllocation.payment_id)
        .where(CustomerPayment.status == PaymentStatus.POSTED)
        .group_by(PaymentAllocation.invoice_id)
    )
    if invoice_ids is not None:
        ids = list(invoice_ids)
        if not ids:
            return {}
        statement = statement.where(PaymentAllocation.invoice_id.in_(ids))
    if as_of is not None:
        statement = statement.where(CustomerPayment.payment_date <= as_of)
    return {invoice_id: amount for invoice_id, amount in session.execute(statement)}


# --- Drafts --------------------------------------------------------------------------


def _build_lines(session: Session, lines: list[InvoiceLineIn], places: int) -> list[InvoiceLine]:
    account_ids = {line.account_id for line in lines}
    accounts = {
        a.id: a for a in session.scalars(select(Account).where(Account.id.in_(account_ids)))
    }
    rate_ids = {line.tax_rate_id for line in lines if line.tax_rate_id is not None}
    rates = {r.id: r for r in session.scalars(select(TaxRate).where(TaxRate.id.in_(rate_ids)))}

    built = []
    for number, line in enumerate(lines, start=1):
        account = accounts.get(line.account_id)
        if account is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, f"Line {number} uses an unknown account"
            )
        if account.type is not AccountType.INCOME:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"Line {number}: {account.code} {account.name} is not an income account",
            )
        rate = None
        if line.tax_rate_id is not None:
            rate = rates.get(line.tax_rate_id)
            if rate is None:
                raise HTTPException(
                    status.HTTP_422_UNPROCESSABLE_CONTENT,
                    f"Line {number} uses an unknown tax rate",
                )
        amount = round_money(line.quantity * line.unit_price, places)
        percent = Decimal(0) if rate is None else rate.rate
        built.append(
            InvoiceLine(
                line_no=number,
                description=line.description,
                quantity=line.quantity,
                unit_price=line.unit_price,
                account_id=account.id,
                tax_rate_id=None if rate is None else rate.id,
                tax_percent=percent,
                amount=amount,
                tax_amount=round_money(amount * percent / 100, places),
            )
        )
    return built


def _set_totals(invoice: Invoice) -> None:
    invoice.subtotal = sum((line.amount for line in invoice.lines), Decimal(0))
    invoice.tax_total = sum((line.tax_amount for line in invoice.lines), Decimal(0))
    invoice.total = invoice.subtotal + invoice.tax_total


def _apply(session: Session, actor: Actor, invoice: Invoice, body: InvoiceIn, *, new: bool) -> None:
    customer = get_customer(session, body.customer_id)
    # A draft made while the customer was active can still be saved after that changes.
    if not customer.is_active and (new or invoice.customer_id != customer.id):
        raise HTTPException(status.HTTP_409_CONFLICT, f"{customer.name} is inactive")
    places = tenant_money_places(session, actor.tenant_id)
    lines = _build_lines(session, body.lines, places)

    invoice.customer_id = customer.id
    invoice.invoice_date = body.invoice_date
    invoice.due_date = body.due_date or body.invoice_date + timedelta(
        days=customer.payment_terms_days
    )
    invoice.reference = body.reference or None
    invoice.notes = body.notes or None
    if new:
        session.add(invoice)
    else:
        # Remove the old lines first, so the new ones can reuse their line numbers.
        invoice.lines.clear()
        session.flush()
    invoice.lines.extend(lines)
    _set_totals(invoice)
    session.flush()


def create_draft(session: Session, actor: Actor, body: InvoiceIn) -> Invoice:
    invoice = Invoice(created_by_id=actor.user_id)
    _apply(session, actor, invoice, body, new=True)
    return invoice


def _require_draft(invoice: Invoice) -> None:
    if invoice.status is not InvoiceStatus.DRAFT:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Only a draft invoice can be changed or deleted. Void a posted invoice instead.",
        )


def update_draft(session: Session, actor: Actor, invoice: Invoice, body: InvoiceIn) -> Invoice:
    _require_draft(invoice)
    _apply(session, actor, invoice, body, new=False)
    return invoice


def delete_draft(session: Session, invoice: Invoice) -> None:
    _require_draft(invoice)
    session.delete(invoice)


# --- Posting and voiding -------------------------------------------------------------


def post_invoice(session: Session, actor: Actor, invoice: Invoice) -> Invoice:
    """Gives a draft the next invoice number and posts its journal entry.

    The entry debits accounts receivable with the invoice total, and credits each line's
    income account and the tax accounts.
    """
    if invoice.status is not InvoiceStatus.DRAFT:
        raise HTTPException(status.HTTP_409_CONFLICT, "This invoice is already posted")
    if invoice.total <= 0:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "An invoice with a total of zero cannot be posted",
        )
    customer = get_customer(session, invoice.customer_id)
    receivable = receivable_account(session)
    rate_ids = {line.tax_rate_id for line in invoice.lines if line.tax_rate_id is not None}
    tax_accounts = dict(
        session.execute(
            select(TaxRate.id, TaxRate.account_id).where(TaxRate.id.in_(rate_ids))
        ).all()
    )

    invoice.number = journals.next_number(session, INVOICE_SEQUENCE)
    label = invoice_label(invoice)

    credits: list[tuple[int, str | None, Decimal]] = [
        (line.account_id, line.description, line.amount) for line in invoice.lines if line.amount
    ]
    tax_by_account: dict[int, Decimal] = {}
    for line in invoice.lines:
        if line.tax_amount and line.tax_rate_id is not None:
            account_id = tax_accounts[line.tax_rate_id]
            tax_by_account[account_id] = (
                tax_by_account.get(account_id, Decimal(0)) + line.tax_amount
            )
    credits += [(account_id, "Tax", amount) for account_id, amount in tax_by_account.items()]

    entry = JournalEntry(
        entry_date=invoice.invoice_date,
        description=f"Invoice {label} to {customer.name}"[:500],
        reference=invoice.reference,
        source_type=SOURCE_TYPE,
        source_id=invoice.id,
        created_by_id=actor.user_id,
        lines=[
            JournalLine(line_no=1, account_id=receivable.id, debit=invoice.total),
            *(
                JournalLine(
                    line_no=number, account_id=account_id, description=description, credit=amount
                )
                for number, (account_id, description, amount) in enumerate(credits, start=2)
            ),
        ],
    )
    session.add(entry)
    session.flush()
    journals.post_entry(session, actor, entry)

    invoice.status = InvoiceStatus.POSTED
    invoice.receivable_account_id = receivable.id
    invoice.journal_entry_id = entry.id
    invoice.posted_at = utcnow_seconds()
    session.flush()
    audit(
        session,
        actor,
        "invoice.posted",
        "invoice",
        invoice.id,
        {
            "number": label,
            "customer": customer.name,
            "invoice_date": str(invoice.invoice_date),
            "total": f"{invoice.total:.4f}",
        },
    )
    return invoice


def void_invoice(session: Session, actor: Actor, invoice: Invoice, on: date) -> Invoice:
    """Cancels a posted invoice by reversing its journal entry. The number is not reused."""
    if invoice.status is not InvoiceStatus.POSTED or invoice.journal_entry_id is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only a posted invoice can be voided")
    if paid_amounts(session, [invoice.id]):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This invoice has payments against it. Void those payments first.",
        )
    label = invoice_label(invoice)
    entry = journals.get_entry(session, invoice.journal_entry_id, lock=True)
    journals.reverse_entry(session, actor, entry, on, f"Void of invoice {label}", document=True)
    invoice.status = InvoiceStatus.VOID
    invoice.voided_at = utcnow_seconds()
    session.flush()
    audit(
        session,
        actor,
        "invoice.voided",
        "invoice",
        invoice.id,
        {"number": label, "total": f"{invoice.total:.4f}", "entry_date": str(on)},
    )
    return invoice


# --- Reading -------------------------------------------------------------------------


def _summary_fields(invoice: Invoice, customer_name: str, paid: Decimal) -> dict:  # type: ignore[type-arg]
    owed = invoice.total - paid if invoice.status is InvoiceStatus.POSTED else Decimal(0)
    return {
        "id": invoice.id,
        "number": invoice.number,
        "status": invoice.status,
        "customer_id": invoice.customer_id,
        "customer_name": customer_name,
        "invoice_date": invoice.invoice_date,
        "due_date": invoice.due_date,
        "reference": invoice.reference,
        "subtotal": invoice.subtotal,
        "tax_total": invoice.tax_total,
        "total": invoice.total,
        "amount_paid": paid,
        "balance": owed,
    }


def _customer_names(session: Session, customer_ids: set[int]) -> dict[int, str]:
    if not customer_ids:
        return {}
    rows = session.execute(select(Customer.id, Customer.name).where(Customer.id.in_(customer_ids)))
    return dict(rows.all())


def to_summaries(session: Session, invoices: list[Invoice]) -> list[InvoiceSummaryOut]:
    names = _customer_names(session, {invoice.customer_id for invoice in invoices})
    paid = paid_amounts(session, [invoice.id for invoice in invoices])
    return [
        InvoiceSummaryOut(
            **_summary_fields(invoice, names[invoice.customer_id], paid.get(invoice.id, Decimal(0)))
        )
        for invoice in invoices
    ]


def to_invoice_out(session: Session, invoice: Invoice) -> InvoiceOut:
    customer = get_customer(session, invoice.customer_id)
    payments = session.execute(
        select(
            CustomerPayment.id,
            CustomerPayment.number,
            CustomerPayment.payment_date,
            PaymentAllocation.amount,
        )
        .join(PaymentAllocation, PaymentAllocation.payment_id == CustomerPayment.id)
        .where(
            PaymentAllocation.invoice_id == invoice.id,
            CustomerPayment.status == PaymentStatus.POSTED,
        )
        .order_by(CustomerPayment.payment_date, CustomerPayment.id)
    ).all()
    paid = sum((row.amount for row in payments), Decimal(0))
    return InvoiceOut(
        **_summary_fields(invoice, customer.name, paid),
        notes=invoice.notes,
        journal_entry_id=invoice.journal_entry_id,
        created_at=invoice.created_at,
        posted_at=invoice.posted_at,
        voided_at=invoice.voided_at,
        lines=[
            InvoiceLineOut(
                id=line.id,
                line_no=line.line_no,
                description=line.description,
                quantity=line.quantity,
                unit_price=line.unit_price,
                account_id=line.account_id,
                tax_rate_id=line.tax_rate_id,
                tax_percent=line.tax_percent,
                amount=line.amount,
                tax_amount=line.tax_amount,
            )
            for line in invoice.lines
        ],
        payments=[
            InvoicePaymentOut(
                payment_id=row.id,
                number=row.number,
                payment_date=row.payment_date,
                amount=row.amount,
            )
            for row in payments
        ],
    )


def list_invoices(
    session: Session,
    *,
    invoice_status: InvoiceStatus | None,
    customer_id: int | None,
    limit: int,
    offset: int,
) -> tuple[list[InvoiceSummaryOut], int]:
    """Invoices newest first, with the number of invoices that match in total."""
    filters = []
    if invoice_status is not None:
        filters.append(Invoice.status == invoice_status)
    if customer_id is not None:
        filters.append(Invoice.customer_id == customer_id)
    total = session.scalar(select(func.count(Invoice.id)).where(*filters)) or 0
    invoices = session.scalars(
        select(Invoice)
        .where(*filters)
        .order_by(Invoice.invoice_date.desc(), Invoice.id.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return to_summaries(session, list(invoices)), total


def open_invoices(session: Session, customer_id: int) -> list[InvoiceSummaryOut]:
    """A customer's posted invoices that are not fully paid, the oldest due date first."""
    invoices = session.scalars(
        select(Invoice)
        .where(Invoice.customer_id == customer_id, Invoice.status == InvoiceStatus.POSTED)
        .order_by(Invoice.due_date, Invoice.id)
    ).all()
    return [s for s in to_summaries(session, list(invoices)) if s.balance > 0]
