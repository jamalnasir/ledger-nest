"""An invoice or credit note as an electronic invoice: UBL 2.1 XML, laid out after the
European standard EN 16931, which Peppol and many national systems build on.

The file carries the same facts as the PDF in a form other accounting systems read.
It is not sent anywhere from here, and it has not been checked by a national validator:
a country that adds its own rules on top of the standard needs those added first.
"""

from collections import defaultdict
from decimal import Decimal
from xml.etree import ElementTree as ET

from app.ledger.documents import money_places
from app.sales.models import Customer, InvoiceKind, TaxKind, TaxRate
from app.sales.schemas import InvoiceOut
from app.tenancy.models import Company

_NS = {
    "cac": "urn:oasis:names:specification:ubl:schema:xsd:CommonAggregateComponents-2",
    "cbc": "urn:oasis:names:specification:ubl:schema:xsd:CommonBasicComponents-2",
}
_ROOTS = {
    InvoiceKind.INVOICE: ("Invoice", "urn:oasis:names:specification:ubl:schema:xsd:Invoice-2"),
    InvoiceKind.CREDIT_NOTE: (
        "CreditNote",
        "urn:oasis:names:specification:ubl:schema:xsd:CreditNote-2",
    ),
}
# The standard's codes for how a line is taxed (UNCL 5305).
_CATEGORIES = {
    TaxKind.STANDARD: "S",
    TaxKind.ZERO: "Z",
    TaxKind.EXEMPT: "E",
    TaxKind.OUT_OF_SCOPE: "O",
    TaxKind.REVERSE_CHARGE: "AE",
}
_REASONS = {
    "E": "Exempt from tax",
    "O": "Outside the scope of tax",
    "AE": "Reverse charge: the customer accounts for the tax",
}
ZERO = Decimal(0)


def _category(rate: TaxRate | None) -> tuple[str, Decimal]:
    """The tax category code of a line and the percentage printed with it."""
    if rate is None:
        return "O", ZERO
    code = _CATEGORIES[rate.kind]
    return code, rate.rate if code == "S" else ZERO


def invoice_ubl(
    invoice: InvoiceOut,
    customer: Customer,
    company: Company,
    rates: dict[int, TaxRate],
    number: str,
) -> bytes:
    currency = invoice.currency or company.base_currency
    places = money_places(currency)
    is_invoice = invoice.kind is InvoiceKind.INVOICE
    root_name, root_ns = _ROOTS[invoice.kind]
    ET.register_namespace("", root_ns)
    for prefix, uri in _NS.items():
        ET.register_namespace(prefix, uri)
    root = ET.Element(f"{{{root_ns}}}{root_name}")

    def add(parent: ET.Element, tag: str, text: str | None = None, **attributes: str) -> ET.Element:
        prefix, name = tag.split(":")
        element = ET.SubElement(parent, f"{{{_NS[prefix]}}}{name}", attributes)
        if text is not None:
            element.text = text
        return element

    def amount(parent: ET.Element, tag: str, value: Decimal) -> None:
        add(parent, tag, f"{value:.{places}f}", currencyID=currency)

    def percent(value: Decimal) -> str:
        return f"{value.normalize():f}"

    def tax_category(parent: ET.Element, tag: str, code: str, rate: Decimal, reason: bool) -> None:
        category = add(parent, tag)
        add(category, "cbc:ID", code)
        if code != "O":
            add(category, "cbc:Percent", percent(rate))
        if reason and code in _REASONS:
            add(category, "cbc:TaxExemptionReason", _REASONS[code])
        add(add(category, "cac:TaxScheme"), "cbc:ID", "VAT")

    def party(
        parent: ET.Element,
        tag: str,
        name: str,
        legal_name: str,
        address: str | None,
        city: str | None,
        country: str | None,
        tax_number: str | None,
    ) -> None:
        holder = add(add(parent, tag), "cac:Party")
        add(add(holder, "cac:PartyName"), "cbc:Name", name)
        postal = add(holder, "cac:PostalAddress")
        if address:
            add(postal, "cbc:StreetName", " ".join(address.split()))
        if city:
            add(postal, "cbc:CityName", city)
        if country:
            add(add(postal, "cac:Country"), "cbc:IdentificationCode", country)
        if tax_number:
            scheme = add(holder, "cac:PartyTaxScheme")
            add(scheme, "cbc:CompanyID", tax_number)
            add(add(scheme, "cac:TaxScheme"), "cbc:ID", "VAT")
        add(add(holder, "cac:PartyLegalEntity"), "cbc:RegistrationName", legal_name)

    add(root, "cbc:CustomizationID", "urn:cen.eu:en16931:2017")
    add(root, "cbc:ID", number)
    add(root, "cbc:IssueDate", invoice.invoice_date.isoformat())
    if is_invoice:
        add(root, "cbc:DueDate", invoice.due_date.isoformat())
        add(root, "cbc:InvoiceTypeCode", "380")
    else:
        add(root, "cbc:CreditNoteTypeCode", "381")
    if invoice.notes:
        add(root, "cbc:Note", invoice.notes)
    add(root, "cbc:DocumentCurrencyCode", currency)
    if invoice.reference:
        add(root, "cbc:BuyerReference", invoice.reference)

    party(
        root,
        "cac:AccountingSupplierParty",
        company.name,
        company.legal_name or company.name,
        company.address,
        company.city,
        company.country,
        company.tax_number,
    )
    party(
        root,
        "cac:AccountingCustomerParty",
        customer.name,
        customer.name,
        customer.address,
        None,
        customer.country,
        customer.tax_number,
    )

    # Tax, summed for each category and percentage.
    groups: dict[tuple[str, Decimal], list[Decimal]] = defaultdict(lambda: [ZERO, ZERO])
    for line in invoice.lines:
        key = _category(rates.get(line.tax_rate_id) if line.tax_rate_id else None)
        groups[key][0] += line.amount
        groups[key][1] += line.tax_amount
    tax_total = add(root, "cac:TaxTotal")
    amount(tax_total, "cbc:TaxAmount", invoice.tax_total)
    for (code, rate), (taxable, tax) in sorted(groups.items()):
        subtotal = add(tax_total, "cac:TaxSubtotal")
        amount(subtotal, "cbc:TaxableAmount", taxable)
        amount(subtotal, "cbc:TaxAmount", tax)
        tax_category(subtotal, "cac:TaxCategory", code, rate, reason=True)

    totals = add(root, "cac:LegalMonetaryTotal")
    amount(totals, "cbc:LineExtensionAmount", invoice.subtotal)
    amount(totals, "cbc:TaxExclusiveAmount", invoice.subtotal)
    amount(totals, "cbc:TaxInclusiveAmount", invoice.total)
    amount(totals, "cbc:PayableAmount", invoice.total)

    line_tag, quantity_tag = (
        ("cac:InvoiceLine", "cbc:InvoicedQuantity")
        if is_invoice
        else ("cac:CreditNoteLine", "cbc:CreditedQuantity")
    )
    for line in invoice.lines:
        element = add(root, line_tag)
        add(element, "cbc:ID", str(line.line_no))
        # C62: "one", the unit code for a plain count.
        add(element, quantity_tag, percent(line.quantity), unitCode="C62")
        amount(element, "cbc:LineExtensionAmount", line.amount)
        item = add(element, "cac:Item")
        add(item, "cbc:Name", line.description)
        code, rate = _category(rates.get(line.tax_rate_id) if line.tax_rate_id else None)
        tax_category(item, "cac:ClassifiedTaxCategory", code, rate, reason=False)
        # The price without tax, also when the invoice was typed with tax included.
        net_price = line.amount / line.quantity if line.quantity else ZERO
        add(add(element, "cac:Price"), "cbc:PriceAmount", f"{net_price:.4f}", currencyID=currency)

    ET.indent(root)
    return bytes(ET.tostring(root, encoding="utf-8", xml_declaration=True))
