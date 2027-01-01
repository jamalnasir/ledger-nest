"""The numbers on the dashboard: where the organisation stands today."""

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.banking.accounts import bank_ledger_account_ids, ledger_balance
from app.banking.models import StatementLine
from app.ledger.models import EntryStatus, FiscalYear, JournalEntry
from app.ledger.reports import profit_and_loss
from app.purchases.models import Bill, BillStatus
from app.purchases.reports import aged_payables
from app.reports.schemas import DashboardOut, MonthOut
from app.sales.models import Invoice, InvoiceStatus
from app.sales.reports import aged_receivables

ZERO = Decimal(0)
_OVERDUE = ("days_1_30", "days_31_60", "days_61_90", "over_90")


def _first_of_month(day: date, months_back: int = 0) -> date:
    month_index = day.year * 12 + day.month - 1 - months_back
    return date(month_index // 12, month_index % 12 + 1, 1)


def _count(session: Session, column: object, *filters: object) -> int:
    return session.scalar(select(func.count(column)).where(*filters)) or 0  # type: ignore[arg-type]


def dashboard(session: Session, today: date) -> DashboardOut:
    cash_ids = bank_ledger_account_ids(session)
    receivables = aged_receivables(session, today).totals
    payables = aged_payables(session, today).totals

    year_start = session.scalar(
        select(FiscalYear.start_date).where(
            FiscalYear.start_date <= today, FiscalYear.end_date >= today
        )
    ) or date(today.year, 1, 1)
    result = profit_and_loss(session, year_start, today)

    months = []
    for back in range(5, -1, -1):
        start = _first_of_month(today, back)
        end = min(_first_of_month(today, back - 1) - timedelta(days=1), today)
        month = profit_and_loss(session, start, end)
        months.append(
            MonthOut(month=start, income=month.total_income, expenses=month.total_expenses)
        )

    return DashboardOut(
        as_of=today,
        cash=sum((ledger_balance(session, account_id, today) for account_id in cash_ids), ZERO),
        bank_accounts=len(cash_ids),
        unmatched_statement_lines=_count(
            session, StatementLine.id, StatementLine.journal_line_id.is_(None)
        ),
        receivables=receivables.total,
        receivables_overdue=sum((getattr(receivables, key) for key in _OVERDUE), ZERO),
        payables=payables.total,
        payables_overdue=sum((getattr(payables, key) for key in _OVERDUE), ZERO),
        draft_invoices=_count(session, Invoice.id, Invoice.status == InvoiceStatus.DRAFT),
        draft_bills=_count(session, Bill.id, Bill.status == BillStatus.DRAFT),
        draft_entries=_count(session, JournalEntry.id, JournalEntry.status == EntryStatus.DRAFT),
        year_start=year_start,
        income=result.total_income,
        expenses=result.total_expenses,
        net_profit=result.net_profit,
        months=months,
    )
