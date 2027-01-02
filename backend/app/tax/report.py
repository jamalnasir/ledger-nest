"""What tax was collected and paid in a period, by tax rate.

The figures come from posted invoices, credit notes, bills and vendor credits, worked out
line by line the same way posting does, so they agree with the ledger. The layout is not
any one country's return: it gives the amounts every return is filled in from.
"""

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ledger.documents import tenant_money_places
from app.ledger.exchange import to_base
from app.purchases.models import (
    Bill,
    BillKind,
    BillLine,
    BillStatus,
    Expense,
    ExpenseLine,
    ExpenseStatus,
)
from app.sales.models import Invoice, InvoiceKind, InvoiceLine, InvoiceStatus, TaxRate
from app.tax.calc import recoverable, split
from app.tax.schemas import TaxReportOut, TaxReportRowOut, TaxReportTotalsOut
from app.tenancy.companies import active_company

ZERO = Decimal(0)


@dataclass
class _Row:
    sales_net: Decimal = ZERO
    sales_tax: Decimal = ZERO
    purchases_net: Decimal = ZERO
    purchases_tax: Decimal = ZERO
    purchases_tax_not_recoverable: Decimal = ZERO
    reverse_charge_tax: Decimal = ZERO
    lines: int = 0


@dataclass
class _Report:
    rows: dict[int | None, _Row] = field(default_factory=dict)

    def row(self, rate_id: int | None) -> _Row:
        return self.rows.setdefault(rate_id, _Row())


def tax_report(session: Session, date_from: date, date_to: date) -> TaxReportOut:
    places = tenant_money_places(session)
    rates = {rate.id: rate for rate in session.scalars(select(TaxRate)).unique()}
    report = _Report()

    sales = session.execute(
        select(
            InvoiceLine.tax_rate_id,
            InvoiceLine.amount,
            InvoiceLine.tax_amount,
            Invoice.kind,
            Invoice.exchange_rate,
        )
        .join(Invoice, Invoice.id == InvoiceLine.invoice_id)
        .where(
            Invoice.status == InvoiceStatus.POSTED,
            Invoice.invoice_date >= date_from,
            Invoice.invoice_date <= date_to,
        )
    )
    # A document in a foreign currency is reported in the company's, at its own rate.
    for rate_id, foreign_amount, foreign_tax, kind, exchange_rate in sales:
        amount = to_base(foreign_amount, exchange_rate, places)
        tax = to_base(foreign_tax, exchange_rate, places)
        sign = -1 if kind is InvoiceKind.CREDIT_NOTE else 1
        rate = rates.get(rate_id) if rate_id is not None else None
        if rate is None:
            row = report.row(None)
            row.sales_net += sign * amount
            row.lines += 1
            continue
        for part, share in split(rate, tax, places):
            row = report.row(part.id)
            row.sales_net += sign * amount
            row.sales_tax += sign * share
            row.lines += 1

    def add_purchase(
        rate_id: int | None, amount: Decimal, tax: Decimal, reverse_tax: Decimal, sign: int
    ) -> None:
        rate = rates.get(rate_id) if rate_id is not None else None
        if rate is None:
            row = report.row(None)
            row.purchases_net += sign * amount
            row.lines += 1
            return
        for part, share in split(rate, tax + reverse_tax, places):
            claimed = recoverable(part, share, places)
            row = report.row(part.id)
            row.purchases_net += sign * amount
            row.purchases_tax += sign * claimed
            row.purchases_tax_not_recoverable += sign * (share - claimed)
            if reverse_tax:
                row.reverse_charge_tax += sign * share
            row.lines += 1

    purchases = session.execute(
        select(
            BillLine.tax_rate_id,
            BillLine.amount,
            BillLine.tax_amount,
            BillLine.reverse_tax_amount,
            Bill.kind,
            Bill.exchange_rate,
        )
        .join(Bill, Bill.id == BillLine.bill_id)
        .where(
            Bill.status == BillStatus.POSTED,
            Bill.bill_date >= date_from,
            Bill.bill_date <= date_to,
        )
    )
    for rate_id, amount, tax, reverse_tax, bill_kind, exchange_rate in purchases:
        add_purchase(
            rate_id,
            to_base(amount, exchange_rate, places),
            to_base(tax, exchange_rate, places),
            to_base(reverse_tax, exchange_rate, places),
            -1 if bill_kind is BillKind.VENDOR_CREDIT else 1,
        )

    paid_on_the_spot = session.execute(
        select(
            ExpenseLine.tax_rate_id,
            ExpenseLine.amount,
            ExpenseLine.tax_amount,
            ExpenseLine.reverse_tax_amount,
        )
        .join(Expense, Expense.id == ExpenseLine.expense_id)
        .where(
            Expense.status == ExpenseStatus.POSTED,
            Expense.expense_date >= date_from,
            Expense.expense_date <= date_to,
        )
    )
    for rate_id, amount, tax, reverse_tax in paid_on_the_spot:
        add_purchase(rate_id, amount, tax, reverse_tax, 1)

    def out(rate_id: int | None, row: _Row) -> TaxReportRowOut:
        rate = rates.get(rate_id) if rate_id is not None else None
        return TaxReportRowOut(
            tax_rate_id=rate_id,
            name=rate.name if rate else "No tax rate",
            kind=rate.kind if rate else None,
            rate=rate.rate if rate else ZERO,
            sales_net=row.sales_net,
            sales_tax=row.sales_tax,
            purchases_net=row.purchases_net,
            purchases_tax=row.purchases_tax,
            purchases_tax_not_recoverable=row.purchases_tax_not_recoverable,
            reverse_charge_tax=row.reverse_charge_tax,
        )

    rows = sorted(
        (out(rate_id, row) for rate_id, row in report.rows.items()),
        key=lambda row: (row.tax_rate_id is None, row.name),
    )
    collected = sum((row.sales_tax + row.reverse_charge_tax for row in rows), ZERO)
    paid = sum((row.purchases_tax for row in rows), ZERO)
    company = active_company(session)
    return TaxReportOut(
        date_from=date_from,
        date_to=date_to,
        tax_name=company.tax_name or "Tax",
        rows=rows,
        totals=TaxReportTotalsOut(
            sales_net=sum((row.sales_net for row in rows), ZERO),
            purchases_net=sum((row.purchases_net for row in rows), ZERO),
            tax_collected=collected,
            tax_paid=paid,
            tax_not_recoverable=sum((row.purchases_tax_not_recoverable for row in rows), ZERO),
            net_payable=collected - paid,
        ),
    )
