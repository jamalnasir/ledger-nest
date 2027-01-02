"""Invoices and credit notes as PDF files."""

from decimal import Decimal

from fpdf import FPDF
from fpdf.enums import XPos, YPos

from app.ledger.documents import money_places
from app.sales.models import Customer, InvoiceKind, InvoiceStatus
from app.sales.schemas import InvoiceOut
from app.tenancy.models import Company

_GREY = (110, 110, 110)
_TITLES = {InvoiceKind.INVOICE: "Invoice", InvoiceKind.CREDIT_NOTE: "Credit note"}


def _text(value: str) -> str:
    """The built-in PDF fonts cover Western European text only; other characters become "?"."""
    return value.encode("latin-1", errors="replace").decode("latin-1")


def invoice_pdf(invoice: InvoiceOut, customer: Customer, company: Company, number: str) -> bytes:
    """One A4 page (more if there are many lines): who, what, and what is owed."""
    currency = company.base_currency
    places = money_places(currency)

    def money(amount: Decimal) -> str:
        return f"{amount:,.{places}f}"

    def quantity(amount: Decimal) -> str:
        return f"{amount.normalize():f}"

    pdf = FPDF(format="A4")
    pdf.set_auto_page_break(auto=True, margin=18)
    pdf.set_margins(18, 18, 18)
    pdf.add_page()
    width = pdf.epw

    def line(text: str, *, size: int = 10, style: str = "", grey: bool = False) -> None:
        pdf.set_font("Helvetica", style, size)
        pdf.set_text_color(*(_GREY if grey else (0, 0, 0)))
        pdf.multi_cell(width, size * 0.5, _text(text), new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    line(company.legal_name or company.name, size=16, style="B")
    seller = [
        company.address,
        " ".join(part for part in (company.city, company.country) if part),
        company.tax_number and f"Tax registration number: {company.tax_number}",
        " | ".join(part for part in (company.phone, company.email, company.website) if part),
    ]
    for detail in seller:
        if detail:
            line(detail, size=9, grey=True)
    pdf.ln(4)
    title = _TITLES[invoice.kind]
    if invoice.status is InvoiceStatus.DRAFT:
        title += " (draft)"
    elif invoice.status is InvoiceStatus.VOID:
        title += " (void)"
    line(f"{title} {number}", size=13, style="B")
    details = [f"Date: {invoice.invoice_date:%d %B %Y}"]
    if invoice.kind is InvoiceKind.INVOICE:
        details.append(f"Due: {invoice.due_date:%d %B %Y}")
    if invoice.reference:
        details.append(f"Reference: {invoice.reference}")
    line("    ".join(details), grey=True)
    pdf.ln(6)

    line("To", size=9, grey=True)
    line(customer.name, style="B")
    for extra in (customer.address, customer.tax_number and f"Tax number: {customer.tax_number}"):
        if extra:
            line(extra)
    pdf.ln(6)

    # Description, quantity, unit price, tax, amount.
    columns = (width - 100, 20, 30, 18, 32)
    pdf.set_font("Helvetica", "B", 9)
    pdf.set_text_color(0, 0, 0)
    for heading, column, align in zip(
        ("Description", "Quantity", "Unit price", "Tax", f"Amount ({currency})"),
        columns,
        ("L", "R", "R", "R", "R"),
        strict=True,
    ):
        pdf.cell(column, 7, heading, border="B", align=align)
    pdf.ln()
    pdf.set_font("Helvetica", "", 9)
    for item in invoice.lines:
        top = pdf.get_y()
        pdf.multi_cell(columns[0], 6, _text(item.description), new_x=XPos.RIGHT, new_y=YPos.TOP)
        bottom = pdf.get_y()
        tax = f"{item.tax_percent.normalize():f}%" if item.tax_rate_id is not None else ""
        for value, column in zip(
            (quantity(item.quantity), money(item.unit_price), tax, money(item.amount)),
            columns[1:],
            strict=True,
        ):
            pdf.cell(column, 6, value, align="R")
        # A long description wraps, so continue below whichever cell ended lowest.
        pdf.set_xy(pdf.l_margin, max(bottom, top + 6, pdf.get_y()))
        if pdf.get_y() == top:
            pdf.ln(6)
    pdf.ln(2)

    def total(label: str, amount: Decimal, *, bold: bool = False) -> None:
        pdf.set_font("Helvetica", "B" if bold else "", 10)
        pdf.cell(width - 32, 7, label, align="R")
        pdf.cell(32, 7, money(amount), align="R", new_x=XPos.LMARGIN, new_y=YPos.NEXT)

    total("Subtotal", invoice.subtotal)
    if invoice.tax_total:
        total("Tax", invoice.tax_total)
    total(f"Total {currency}", invoice.total, bold=True)
    if invoice.status is InvoiceStatus.POSTED and invoice.kind is InvoiceKind.INVOICE:
        if invoice.amount_paid:
            total("Paid", -invoice.amount_paid)
        if invoice.amount_credited:
            total("Credit applied", -invoice.amount_credited)
        if invoice.amount_paid or invoice.amount_credited:
            total(f"Still owed {currency}", invoice.balance, bold=True)

    if invoice.notes:
        pdf.ln(6)
        line("Notes", size=9, grey=True)
        line(invoice.notes)
    return bytes(pdf.output())
