"""Cash expected over the coming weeks, and which customers pay late."""

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.banking.accounts import bank_ledger_account_ids, ledger_balance
from app.insights.schemas import ForecastOut, ForecastWeekOut, LatePayerOut
from app.ledger.documents import tenant_money_places
from app.loans.models import Loan
from app.loans.service import schedule as loan_schedule
from app.purchases import bills
from app.purchases.models import Bill, BillKind, BillStatus
from app.sales import invoices
from app.sales.models import (
    Customer,
    CustomerPayment,
    Invoice,
    InvoiceKind,
    InvoiceStatus,
    PaymentAllocation,
    PaymentStatus,
)

ZERO = Decimal(0)


def _open_invoices(session: Session) -> list[tuple[Invoice, Decimal]]:
    """Posted invoices with what is still owed on each, in the company's currency."""
    rows = list(
        session.scalars(
            select(Invoice).where(
                Invoice.kind == InvoiceKind.INVOICE, Invoice.status == InvoiceStatus.POSTED
            )
        )
    )
    paid = invoices.paid_amounts(session, base=True)
    credited = invoices.credited_amounts(session, base=True)
    found = []
    for invoice in rows:
        owed = invoice.base_total - paid.get(invoice.id, ZERO) - credited.get(invoice.id, ZERO)
        if owed > 0:
            found.append((invoice, owed))
    return found


def _lateness(session: Session) -> dict[int, tuple[int, int]]:
    """For each customer: how many days after the due date their money arrived, on
    average weighted by amount, and how many payments that is worked out from.
    """
    rows = session.execute(
        select(
            Invoice.customer_id,
            Invoice.due_date,
            PaymentAllocation.allocated_on,
            PaymentAllocation.base_amount,
        )
        .join(PaymentAllocation, PaymentAllocation.invoice_id == Invoice.id)
        .join(CustomerPayment, CustomerPayment.id == PaymentAllocation.payment_id)
        .where(CustomerPayment.status == PaymentStatus.POSTED)
    )
    weighted: dict[int, list[Decimal]] = {}
    for customer_id, due_date, paid_on, amount in rows:
        totals = weighted.setdefault(customer_id, [ZERO, ZERO, ZERO])
        totals[0] += amount * max((paid_on - due_date).days, 0)
        totals[1] += amount
        totals[2] += 1
    return {
        customer_id: (int(days / amount) if amount else 0, int(count))
        for customer_id, (days, amount, count) in weighted.items()
    }


def late_payers(session: Session, today: date) -> list[LatePayerOut]:
    """Customers by how late they pay, with what they owe now. The latest first."""
    lateness = _lateness(session)
    owed: dict[int, list[Decimal]] = {}
    for invoice, amount in _open_invoices(session):
        totals = owed.setdefault(invoice.customer_id, [ZERO, ZERO])
        totals[0] += amount
        if invoice.due_date < today:
            totals[1] += amount
    ids = set(lateness) | set(owed)
    names = dict(
        session.execute(select(Customer.id, Customer.name).where(Customer.id.in_(ids))).all()
    )
    rows = []
    for customer_id in ids:
        days, count = lateness.get(customer_id, (0, 0))
        open_amount, overdue = owed.get(customer_id, [ZERO, ZERO])
        rows.append(
            LatePayerOut(
                customer_id=customer_id,
                customer_name=names.get(customer_id, ""),
                average_days_late=days,
                payments_counted=count,
                open=open_amount,
                overdue=overdue,
                rating="very_late" if days > 30 else "late" if days > 5 else "on_time",
            )
        )
    rows.sort(key=lambda row: (-row.average_days_late, -row.overdue, row.customer_name.lower()))
    return rows


def cash_forecast(session: Session, today: date, weeks: int = 12) -> ForecastOut:
    """Cash week by week: what is in the bank, plus invoices as customers usually pay
    them, less bills on their due dates and loan instalments.

    It knows only what is in the books: no sales not yet invoiced, no payroll, no tax
    payments. Anything already overdue is assumed to move this week.
    """
    places = tenant_money_places(session)
    horizon = today + timedelta(days=7 * weeks - 1)
    inflow = [ZERO] * weeks
    outflow = [ZERO] * weeks

    def week_of(day: date) -> int | None:
        day = max(day, today)
        return (day - today).days // 7 if day <= horizon else None

    lateness = _lateness(session)
    receivables = ZERO
    for invoice, amount in _open_invoices(session):
        usual = lateness.get(invoice.customer_id, (0, 0))[0]
        week = week_of(invoice.due_date + timedelta(days=usual))
        if week is not None:
            inflow[week] += amount
            receivables += amount

    payables = ZERO
    open_bills = list(
        session.scalars(
            select(Bill).where(Bill.kind == BillKind.BILL, Bill.status == BillStatus.POSTED)
        )
    )
    paid = bills.paid_amounts(session, base=True)
    credited = bills.credited_amounts(session, base=True)
    for bill in open_bills:
        owed = bill.base_total - paid.get(bill.id, ZERO) - credited.get(bill.id, ZERO)
        week = week_of(bill.due_date)
        if owed > 0 and week is not None:
            outflow[week] += owed
            payables += owed

    loan_payments = ZERO
    for loan in session.scalars(select(Loan)):
        done = sum(1 for payment in loan.payments if payment.status.value == "posted")
        for row in loan_schedule(loan, places)[done:]:
            week = week_of(row.due_date)
            if week is None:
                break
            outflow[week] += row.principal + row.interest
            loan_payments += row.principal + row.interest

    opening = sum(
        (
            ledger_balance(session, account_id, today)
            for account_id in bank_ledger_account_ids(session)
        ),
        ZERO,
    )
    balance = opening
    rows = []
    for index in range(weeks):
        balance += inflow[index] - outflow[index]
        rows.append(
            ForecastWeekOut(
                week_start=today + timedelta(days=7 * index),
                inflow=inflow[index],
                outflow=outflow[index],
                balance=balance,
            )
        )
    lowest = min(rows, key=lambda row: row.balance)
    return ForecastOut(
        as_of=today,
        opening_cash=opening,
        weeks=rows,
        lowest_balance=lowest.balance,
        lowest_week=lowest.week_start,
        receivables=receivables,
        payables=payables,
        loan_payments=loan_payments,
    )
