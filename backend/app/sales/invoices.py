"""Sales invoices and credit notes: drafts, posting to the ledger, voiding and credit."""

from collections.abc import Iterable
from datetime import date, timedelta
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.approvals.service import check_approved
from app.core.config import get_settings
from app.core.db import utcnow_seconds
from app.core.mail import Attachment, Email
from app.inventory import postings as stock_postings
from app.inventory import stock
from app.items.service import check_items
from app.ledger import exchange, journals, numbering
from app.ledger.approvals import check_second_person
from app.ledger.common import Actor, audit
from app.ledger.dimensions import check_tags
from app.ledger.documents import money_places, tenant_money_places
from app.ledger.models import Account, AccountType, JournalEntry, JournalLine
from app.platform.limits import check_can_post_document
from app.projects.checks import check_project
from app.sales.customers import get_customer
from app.sales.models import (
    CreditAllocation,
    Customer,
    CustomerPayment,
    Invoice,
    InvoiceKind,
    InvoiceLine,
    InvoiceStatus,
    PaymentAllocation,
    PaymentStatus,
    TaxKind,
    TaxRate,
)
from app.sales.pdf import invoice_pdf
from app.sales.schemas import (
    InvoiceCreateIn,
    InvoiceCreditOut,
    InvoiceIn,
    InvoiceLineIn,
    InvoiceLineOut,
    InvoiceOut,
    InvoicePaymentOut,
    InvoiceSummaryOut,
)
from app.sales.settings import receivable_account
from app.tax.calc import line_tax
from app.tax.calc import split as split_tax
from app.tax.ubl import invoice_ubl
from app.tenancy.companies import active_company

SOURCE_TYPE = "invoice"
ZERO = Decimal(0)
# For each kind: the number sequence, the prefix of the number, and what to call it.
KINDS: dict[InvoiceKind, tuple[str, str, str]] = {
    InvoiceKind.INVOICE: ("invoice", "INV", "invoice"),
    InvoiceKind.CREDIT_NOTE: ("credit_note", "CN", "credit note"),
}


def invoice_label(invoice: Invoice) -> str:
    return numbering.label(KINDS[invoice.kind][0], invoice.number, invoice)


def _noun(invoice: Invoice) -> str:
    return KINDS[invoice.kind][2]


def _increases_control_account(invoice: Invoice) -> bool:
    """Whether posting adds to what is owed: an invoice does, a credit note takes away."""
    return invoice.kind is InvoiceKind.INVOICE


def get_invoice(session: Session, invoice_id: int, *, lock: bool = False) -> Invoice:
    statement = select(Invoice).where(Invoice.id == invoice_id)
    if lock:
        statement = statement.with_for_update()
    invoice = session.scalar(statement)
    if invoice is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Invoice not found")
    return invoice


# --- What has been settled -----------------------------------------------------------


def paid_amounts(
    session: Session,
    invoice_ids: Iterable[int] | None = None,
    *,
    as_of: date | None = None,
    base: bool = False,
) -> dict[int, Decimal]:
    """What has been paid on each invoice, from payments that are not void.

    With `as_of`, only money put against the invoice on or before that day counts.
    With `base`, the amounts are in the company's currency, not the invoice's.
    """
    amount = PaymentAllocation.base_amount if base else PaymentAllocation.amount
    statement = (
        select(PaymentAllocation.invoice_id, func.sum(amount))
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
        statement = statement.where(PaymentAllocation.allocated_on <= as_of)
    return {invoice_id: amount for invoice_id, amount in session.execute(statement)}


def credited_amounts(
    session: Session,
    invoice_ids: Iterable[int] | None = None,
    *,
    as_of: date | None = None,
    by_credit_note: bool = False,
    base: bool = False,
) -> dict[int, Decimal]:
    """Credit applied: to each invoice, or with `by_credit_note` from each credit note.

    A credit note with credit applied cannot be voided, so every allocation counts.
    """
    column = CreditAllocation.credit_note_id if by_credit_note else CreditAllocation.invoice_id
    amount = CreditAllocation.amount
    if base:
        amount = (
            CreditAllocation.credit_base_amount if by_credit_note else CreditAllocation.base_amount
        )
    statement = select(column, func.sum(amount)).group_by(column)
    if invoice_ids is not None:
        ids = list(invoice_ids)
        if not ids:
            return {}
        statement = statement.where(column.in_(ids))
    if as_of is not None:
        statement = statement.where(CreditAllocation.allocated_on <= as_of)
    return {document_id: amount for document_id, amount in session.execute(statement)}


def check_allocations(
    session: Session,
    customer: Customer,
    wanted: dict[int, Decimal],
    available: Decimal,
    currency: str | None = None,
) -> dict[int, Invoice]:
    """Checks that `wanted` (amounts by invoice) can be put against the customer's invoices.

    Locks the invoices, so two payments at once cannot both settle the same balance.
    """
    if sum(wanted.values(), ZERO) > available:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"Only {available:.2f} is available to put against invoices"
        )
    invoices = {
        invoice.id: invoice
        for invoice in session.scalars(
            select(Invoice).where(Invoice.id.in_(wanted)).order_by(Invoice.id).with_for_update()
        )
    }
    paid = paid_amounts(session, wanted)
    credited = credited_amounts(session, wanted)
    for invoice_id, amount in wanted.items():
        invoice = invoices.get(invoice_id)
        if (
            invoice is None
            or invoice.customer_id != customer.id
            or invoice.kind is not InvoiceKind.INVOICE
        ):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"One of the invoices does not belong to {customer.name}",
            )
        label = invoice_label(invoice)
        if invoice.status is not InvoiceStatus.POSTED or invoice.receivable_account_id is None:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"Invoice {label} is {invoice.status.value}, so it cannot be paid",
            )
        if invoice.currency != currency:
            base = active_company(session).base_currency
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"Invoice {label} is in {invoice.currency or base}. It can be settled only "
                f"in that currency, not in {currency or base}.",
            )
        owed = invoice.total - paid.get(invoice_id, ZERO) - credited.get(invoice_id, ZERO)
        if amount > owed:
            raise HTTPException(
                status.HTTP_409_CONFLICT, f"Invoice {label} has only {owed:.2f} left to pay"
            )
    return invoices


def settle_base(session: Session, invoice: Invoice, amount: Decimal, places: int) -> Decimal:
    """What settling `amount` of an invoice takes off it in the company's currency.

    Call it before the allocation is saved: it reads what is still open.
    """
    if invoice.exchange_rate is None:
        return amount
    paid = paid_amounts(session, [invoice.id]).get(invoice.id, ZERO)
    credited = credited_amounts(session, [invoice.id]).get(invoice.id, ZERO)
    paid_base = paid_amounts(session, [invoice.id], base=True).get(invoice.id, ZERO)
    credited_base = credited_amounts(session, [invoice.id], base=True).get(invoice.id, ZERO)
    return exchange.share(
        amount,
        invoice.total - paid - credited,
        invoice.base_total - paid_base - credited_base,
        invoice.exchange_rate,
        places,
    )


# --- Drafts --------------------------------------------------------------------------


def _build_lines(
    session: Session, lines: list[InvoiceLineIn], places: int, *, inclusive: bool = False
) -> list[InvoiceLine]:
    account_ids = {line.account_id for line in lines}
    accounts = {
        a.id: a for a in session.scalars(select(Account).where(Account.id.in_(account_ids)))
    }
    rate_ids = {line.tax_rate_id for line in lines if line.tax_rate_id is not None}
    rates = {
        r.id: r for r in session.scalars(select(TaxRate).where(TaxRate.id.in_(rate_ids))).unique()
    }

    check_items(session, {line.item_id for line in lines})
    stock.check_warehouses(session, (line.warehouse_id for line in lines))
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
        taxed = line_tax(
            rate, line.quantity * line.unit_price, places, inclusive=inclusive, purchase=False
        )
        built.append(
            InvoiceLine(
                line_no=number,
                description=line.description,
                quantity=line.quantity,
                unit_price=line.unit_price,
                account_id=account.id,
                tax_rate_id=None if rate is None else rate.id,
                item_id=line.item_id,
                warehouse_id=line.warehouse_id,
                tax_percent=taxed.percent,
                amount=taxed.amount,
                tax_amount=taxed.tax_amount,
            )
        )
    return built


def _set_totals(invoice: Invoice) -> None:
    invoice.subtotal = sum((line.amount for line in invoice.lines), ZERO)
    invoice.tax_total = sum((line.tax_amount for line in invoice.lines), ZERO)
    invoice.total = invoice.subtotal + invoice.tax_total


def _apply(session: Session, actor: Actor, invoice: Invoice, body: InvoiceIn, *, new: bool) -> None:
    customer = get_customer(session, body.customer_id)
    # A draft made while the customer was active can still be saved after that changes.
    if not customer.is_active and (new or invoice.customer_id != customer.id):
        raise HTTPException(status.HTTP_409_CONFLICT, f"{customer.name} is inactive")
    currency, rate = exchange.document_currency(session, body.currency, body.exchange_rate)
    places = money_places(currency) if currency else tenant_money_places(session, actor.tenant_id)
    lines = _build_lines(session, body.lines, places, inclusive=body.prices_include_tax)

    invoice.customer_id = customer.id
    invoice.currency, invoice.exchange_rate = currency, rate
    invoice.invoice_date = body.invoice_date
    if invoice.kind is InvoiceKind.INVOICE:
        invoice.due_date = body.due_date or body.invoice_date + timedelta(
            days=customer.payment_terms_days
        )
    else:
        invoice.due_date = body.invoice_date  # nothing falls due on a credit note
    invoice.reference = body.reference or None
    invoice.notes = body.notes or None
    check_tags(session, {body.branch_id}, {body.department_id})
    invoice.branch_id = body.branch_id
    invoice.department_id = body.department_id
    check_project(session, body.project_id)
    invoice.project_id = body.project_id
    invoice.prices_include_tax = body.prices_include_tax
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
    kind = body.kind if isinstance(body, InvoiceCreateIn) else InvoiceKind.INVOICE
    invoice = Invoice(kind=kind, created_by_id=actor.user_id)
    _apply(session, actor, invoice, body, new=True)
    return invoice


def _require_draft(invoice: Invoice) -> None:
    if invoice.status is not InvoiceStatus.DRAFT:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Only a draft {_noun(invoice)} can be changed or deleted. Void a posted one instead.",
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
    """Gives a draft the next number of its kind and posts its journal entry.

    An invoice debits accounts receivable with its total, and credits each line's income
    account and the tax accounts. A credit note is the same entry the other way round.
    Lines that sell stock also take it out of the warehouse, and move what it cost from
    inventory to cost of goods sold.
    """
    noun = _noun(invoice)
    if invoice.status is not InvoiceStatus.DRAFT:
        raise HTTPException(status.HTTP_409_CONFLICT, f"This {noun} is already posted")
    check_second_person(session, actor, invoice.created_by_id, noun)
    if invoice.total <= 0:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"With a total of zero, this {noun} cannot be posted",
        )
    check_can_post_document(session, actor.tenant_id)
    check_approved(
        session,
        invoice.kind.value,
        invoice.id,
        exchange.to_base(
            invoice.total, invoice.exchange_rate, tenant_money_places(session, actor.tenant_id)
        ),
    )
    customer = get_customer(session, invoice.customer_id)
    receivable = receivable_account(session)
    rate_ids = {line.tax_rate_id for line in invoice.lines if line.tax_rate_id is not None}
    rates = {
        r.id: r for r in session.scalars(select(TaxRate).where(TaxRate.id.in_(rate_ids))).unique()
    }
    base_places = tenant_money_places(session, actor.tenant_id)
    places = money_places(invoice.currency) if invoice.currency else base_places

    invoice.number = journals.next_number(session, KINDS[invoice.kind][0])
    label = invoice_label(invoice)

    amounts: list[tuple[int, str | None, Decimal]] = [
        (line.account_id, line.description, line.amount) for line in invoice.lines if line.amount
    ]
    # Tax collected, by the account of each tax. A group's tax is shared among its parts.
    tax_by_account: dict[int, Decimal] = {}
    for line in invoice.lines:
        if line.tax_amount and line.tax_rate_id is not None:
            for part, share in split_tax(rates[line.tax_rate_id], line.tax_amount, places):
                tax_by_account[part.account_id] = tax_by_account.get(part.account_id, ZERO) + share
    amounts += [(account_id, "Tax", amount) for account_id, amount in tax_by_account.items()]
    stock_lines = stock_postings.post_sale(session, invoice, label, base_places)

    # The control account (receivables) takes the total on one side, the lines the other.
    control_side, line_side = ("debit", "credit")
    if not _increases_control_account(invoice):
        control_side, line_side = line_side, control_side
    entry = JournalEntry(
        entry_date=invoice.invoice_date,
        description=f"{noun.capitalize()} {label} to {customer.name}"[:500],
        reference=invoice.reference,
        source_type=SOURCE_TYPE,
        source_id=invoice.id,
        created_by_id=actor.user_id,
        lines=[
            JournalLine(line_no=1, account_id=receivable.id, **{control_side: invoice.total}),
            *(
                JournalLine(
                    line_no=number,
                    account_id=account_id,
                    description=description,
                    **{line_side: amount},
                )
                for number, (account_id, description, amount) in enumerate(amounts, start=2)
            ),
            *(
                JournalLine(
                    line_no=number,
                    account_id=posting.account_id,
                    description=posting.description,
                    debit=posting.debit,
                    credit=posting.credit,
                )
                for number, posting in enumerate(stock_lines, start=len(amounts) + 2)
            ),
        ],
    )
    invoice.base_total = invoice.total
    if invoice.currency is not None and invoice.exchange_rate is not None:
        invoice.base_total = exchange.convert_entry(
            entry,
            entry.lines[0],
            invoice.currency,
            invoice.exchange_rate,
            base_places,
            base_only=len(stock_lines),
        )
    for journal_line in entry.lines:
        journal_line.branch_id = invoice.branch_id
        journal_line.department_id = invoice.department_id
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
        f"{invoice.kind.value}.posted",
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
    """Cancels a posted document by reversing its journal entry. The number is not reused."""
    noun = _noun(invoice)
    if invoice.status is not InvoiceStatus.POSTED or invoice.journal_entry_id is None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Only a posted {noun} can be voided")
    if invoice.kind is InvoiceKind.CREDIT_NOTE:
        if credited_amounts(session, [invoice.id], by_credit_note=True):
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "This credit note is applied to invoices. Take it off those invoices first.",
            )
    elif paid_amounts(session, [invoice.id]) or credited_amounts(session, [invoice.id]):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This invoice has payments or credit against it. Remove those first.",
        )
    label = invoice_label(invoice)
    stock.undo_source(session, SOURCE_TYPE, invoice.id, on)
    entry = journals.get_entry(session, invoice.journal_entry_id, lock=True)
    journals.reverse_entry(session, actor, entry, on, f"Void of {noun} {label}", document=True)
    invoice.status = InvoiceStatus.VOID
    invoice.voided_at = utcnow_seconds()
    session.flush()
    audit(
        session,
        actor,
        f"{invoice.kind.value}.voided",
        "invoice",
        invoice.id,
        {"number": label, "total": f"{invoice.total:.4f}", "entry_date": str(on)},
    )
    return invoice


# --- Applying a credit note ----------------------------------------------------------


def _require_posted_credit_note(credit_note: Invoice) -> None:
    if credit_note.kind is not InvoiceKind.CREDIT_NOTE:
        raise HTTPException(status.HTTP_409_CONFLICT, "This is not a credit note")
    if credit_note.status is not InvoiceStatus.POSTED:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only a posted credit note can be applied")


def apply_credit(
    session: Session, actor: Actor, credit_note: Invoice, wanted: dict[int, Decimal], on: date
) -> None:
    """Puts some or all of a credit note against the customer's invoices.

    Both documents are already in accounts receivable, so nothing is posted, unless
    they are in a foreign currency and were booked at different rates: the difference
    is then an exchange gain or loss.
    """
    _require_posted_credit_note(credit_note)
    customer = get_customer(session, credit_note.customer_id)
    applied = credited_amounts(session, [credit_note.id], by_credit_note=True)
    remaining = credit_note.total - applied.get(credit_note.id, ZERO)
    invoices = check_allocations(session, customer, wanted, remaining, credit_note.currency)
    applied_base = credited_amounts(session, [credit_note.id], by_credit_note=True, base=True)
    remaining_base = credit_note.base_total - applied_base.get(credit_note.id, ZERO)
    places = tenant_money_places(session, actor.tenant_id)
    applied_on = max(on, credit_note.invoice_date)
    label = invoice_label(credit_note)
    existing = {
        allocation.invoice_id: allocation
        for allocation in session.scalars(
            select(CreditAllocation).where(CreditAllocation.credit_note_id == credit_note.id)
        )
    }
    differences: list[tuple[Invoice, Decimal]] = []
    for invoice_id, amount in wanted.items():
        invoice = invoices[invoice_id]
        settled = settle_base(session, invoice, amount, places)
        used = exchange.share(amount, remaining, remaining_base, credit_note.exchange_rate, places)
        remaining, remaining_base = remaining - amount, remaining_base - used
        differences.append((invoice, used - settled))
        if invoice_id in existing:
            existing[invoice_id].amount += amount
            existing[invoice_id].base_amount += settled
            existing[invoice_id].credit_base_amount += used
        else:
            session.add(
                CreditAllocation(
                    credit_note_id=credit_note.id,
                    invoice_id=invoice_id,
                    amount=amount,
                    base_amount=settled,
                    credit_base_amount=used,
                    allocated_on=applied_on,
                )
            )
    session.flush()
    for invoice, difference in differences:
        if difference and invoice.receivable_account_id is not None:
            exchange.post_difference(
                session,
                actor,
                on=applied_on,
                control_account_id=invoice.receivable_account_id,
                control_debit=difference,
                description=f"Exchange difference: credit note {label} applied to invoice "
                f"{invoice_label(invoice)}",
                source_type=SOURCE_TYPE,
                source_id=credit_note.id,
            )
    audit(
        session,
        actor,
        "credit_note.applied",
        "invoice",
        credit_note.id,
        {
            "number": invoice_label(credit_note),
            "invoices": {invoice_label(invoices[i]): f"{a:.4f}" for i, a in wanted.items()},
        },
    )


def unapply_credit(session: Session, actor: Actor, credit_note: Invoice, invoice_id: int) -> None:
    """Takes a credit note off one invoice, which is owed again."""
    _require_posted_credit_note(credit_note)
    allocation = session.scalar(
        select(CreditAllocation).where(
            CreditAllocation.credit_note_id == credit_note.id,
            CreditAllocation.invoice_id == invoice_id,
        )
    )
    if allocation is None:
        raise HTTPException(
            status.HTTP_404_NOT_FOUND, "This credit note is not applied to that invoice"
        )
    audit(
        session,
        actor,
        "credit_note.unapplied",
        "invoice",
        credit_note.id,
        {
            "number": invoice_label(credit_note),
            "invoice_id": invoice_id,
            "amount": f"{allocation.amount:.4f}",
        },
    )
    # An exchange difference posted when the credit was applied is taken back.
    difference = allocation.credit_base_amount - allocation.base_amount
    invoice = get_invoice(session, invoice_id)
    session.delete(allocation)
    session.flush()
    if difference and invoice.receivable_account_id is not None:
        exchange.post_difference(
            session,
            actor,
            on=utcnow_seconds().date(),
            control_account_id=invoice.receivable_account_id,
            control_debit=-difference,
            description=f"Exchange difference undone: credit note {invoice_label(credit_note)} "
            f"taken off invoice {invoice_label(invoice)}",
            source_type=SOURCE_TYPE,
            source_id=credit_note.id,
        )


# --- Reading -------------------------------------------------------------------------


def _summary_fields(invoice: Invoice, customer_name: str, paid: Decimal, credited: Decimal) -> dict:  # type: ignore[type-arg]
    open_amount = invoice.total - paid - credited
    return {
        "id": invoice.id,
        "kind": invoice.kind,
        "number": invoice.number,
        "status": invoice.status,
        "customer_id": invoice.customer_id,
        "customer_name": customer_name,
        "invoice_date": invoice.invoice_date,
        "due_date": invoice.due_date,
        "reference": invoice.reference,
        "branch_id": invoice.branch_id,
        "department_id": invoice.department_id,
        "project_id": invoice.project_id,
        "prices_include_tax": invoice.prices_include_tax,
        "subtotal": invoice.subtotal,
        "tax_total": invoice.tax_total,
        "total": invoice.total,
        "currency": invoice.currency,
        "exchange_rate": invoice.exchange_rate,
        "base_total": invoice.base_total,
        "amount_paid": paid,
        "amount_credited": credited,
        "balance": open_amount if invoice.status is InvoiceStatus.POSTED else ZERO,
    }


def _customer_names(session: Session, customer_ids: set[int]) -> dict[int, str]:
    if not customer_ids:
        return {}
    rows = session.execute(select(Customer.id, Customer.name).where(Customer.id.in_(customer_ids)))
    return dict(rows.all())


def to_summaries(session: Session, invoices: list[Invoice]) -> list[InvoiceSummaryOut]:
    names = _customer_names(session, {invoice.customer_id for invoice in invoices})
    ids = [invoice.id for invoice in invoices]
    paid = paid_amounts(session, ids)
    credited = credited_amounts(session, ids)
    applied = credited_amounts(session, ids, by_credit_note=True)
    return [
        InvoiceSummaryOut(
            **_summary_fields(
                invoice,
                names[invoice.customer_id],
                paid.get(invoice.id, ZERO),
                (credited if invoice.kind is InvoiceKind.INVOICE else applied).get(
                    invoice.id, ZERO
                ),
            )
        )
        for invoice in invoices
    ]


def _credits(session: Session, invoice: Invoice) -> list[InvoiceCreditOut]:
    """For an invoice, the credit notes applied to it; for a credit note, its invoices."""
    if invoice.kind is InvoiceKind.INVOICE:
        mine, other = CreditAllocation.invoice_id, CreditAllocation.credit_note_id
    else:
        mine, other = CreditAllocation.credit_note_id, CreditAllocation.invoice_id
    rows = session.execute(
        select(Invoice.id, Invoice.number, CreditAllocation.allocated_on, CreditAllocation.amount)
        .join(CreditAllocation, other == Invoice.id)
        .where(mine == invoice.id)
        .order_by(CreditAllocation.allocated_on, CreditAllocation.id)
    ).all()
    return [
        InvoiceCreditOut(
            invoice_id=row.id, number=row.number, allocated_on=row.allocated_on, amount=row.amount
        )
        for row in rows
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
    credits = _credits(session, invoice)
    return InvoiceOut(
        **_summary_fields(
            invoice,
            customer.name,
            sum((row.amount for row in payments), ZERO),
            sum((credit.amount for credit in credits), ZERO),
        ),
        notes=invoice.notes,
        journal_entry_id=invoice.journal_entry_id,
        created_at=invoice.created_at,
        posted_at=invoice.posted_at,
        voided_at=invoice.voided_at,
        sent_at=invoice.sent_at,
        lines=[
            InvoiceLineOut(
                id=line.id,
                line_no=line.line_no,
                description=line.description,
                quantity=line.quantity,
                unit_price=line.unit_price,
                account_id=line.account_id,
                tax_rate_id=line.tax_rate_id,
                item_id=line.item_id,
                warehouse_id=line.warehouse_id,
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
        credits=credits,
    )


def list_invoices(
    session: Session,
    *,
    kind: InvoiceKind | None,
    invoice_status: InvoiceStatus | None,
    customer_id: int | None,
    limit: int,
    offset: int,
) -> tuple[list[InvoiceSummaryOut], int]:
    """Documents newest first, with the number that match in total."""
    filters = []
    if kind is not None:
        filters.append(Invoice.kind == kind)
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
    """A customer's posted invoices that are not fully settled, the oldest due date first."""
    invoices = session.scalars(
        select(Invoice)
        .where(
            Invoice.customer_id == customer_id,
            Invoice.kind == InvoiceKind.INVOICE,
            Invoice.status == InvoiceStatus.POSTED,
        )
        .order_by(Invoice.due_date, Invoice.id)
    ).all()
    return [s for s in to_summaries(session, list(invoices)) if s.balance > 0]


# --- PDF and email -------------------------------------------------------------------


def render_pdf(session: Session, actor: Actor, invoice: Invoice) -> tuple[str, bytes]:
    """The document as a PDF file: its file name and its bytes."""
    company = active_company(session)
    customer = get_customer(session, invoice.customer_id)
    out = to_invoice_out(session, invoice)
    number = "Draft" if invoice.number is None else invoice_label(invoice)
    reverse_charge = any(
        rate.kind is TaxKind.REVERSE_CHARGE for rate in _rates_of(session, invoice).values()
    )
    content = invoice_pdf(out, customer, company, number, reverse_charge=reverse_charge)
    return f"{number}.pdf", content


def _rates_of(session: Session, invoice: Invoice) -> dict[int, TaxRate]:
    rate_ids = {line.tax_rate_id for line in invoice.lines if line.tax_rate_id is not None}
    return {
        rate.id: rate
        for rate in session.scalars(select(TaxRate).where(TaxRate.id.in_(rate_ids))).unique()
    }


def render_ubl(session: Session, invoice: Invoice) -> tuple[str, bytes]:
    """The posted document as an electronic invoice (UBL 2.1): file name and bytes."""
    if invoice.status is not InvoiceStatus.POSTED:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Only a posted {_noun(invoice)} can be exported as an electronic invoice",
        )
    number = invoice_label(invoice)
    content = invoice_ubl(
        to_invoice_out(session, invoice),
        get_customer(session, invoice.customer_id),
        active_company(session),
        _rates_of(session, invoice),
        number,
    )
    return f"{number}.xml", content


def prepare_email(
    session: Session, actor: Actor, invoice: Invoice, to: str | None, message: str | None
) -> Email:
    """Builds the email that sends a posted invoice or credit note to the customer.

    Marks the document as sent, if the server sends email. The caller commits, then hands
    the email to `mail.send`.
    """
    noun = _noun(invoice)
    if invoice.status is not InvoiceStatus.POSTED:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"Only a posted {noun} can be sent. Post it first."
        )
    customer = get_customer(session, invoice.customer_id)
    recipient = to or customer.email
    if not recipient:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"{customer.name} has no email address. Add one, or enter an address to send to.",
        )
    company = active_company(session)
    organisation = company.legal_name or company.name
    currency = invoice.currency or company.base_currency
    filename, content = render_pdf(session, actor, invoice)
    label = invoice_label(invoice)
    paragraphs = [f"Hello {customer.name},"]
    if message:
        paragraphs.append(message)
    if invoice.kind is InvoiceKind.INVOICE:
        paragraphs.append(
            f"Please find attached invoice {label} for {currency} {invoice.total:,.2f}, "
            f"due on {invoice.due_date:%d %B %Y}."
        )
    else:
        paragraphs.append(
            f"Please find attached credit note {label} for {currency} {invoice.total:,.2f}."
        )
    paragraphs.append(f"Thank you,\n{organisation}")
    # With MAIL_BACKEND=log nothing leaves the server, so the document is not marked sent.
    if get_settings().mail_backend != "log":
        invoice.sent_at = utcnow_seconds()
        session.flush()
        audit(
            session,
            actor,
            f"{invoice.kind.value}.sent",
            "invoice",
            invoice.id,
            {"number": label, "to": recipient},
        )
    return Email(
        to=recipient,
        subject=f"{noun.capitalize()} {label} from {organisation}",
        body="\n\n".join(paragraphs) + "\n",
        attachments=(Attachment(filename, content),),
    )
