from datetime import date

from pydantic import BaseModel

from app.ledger.schemas import MoneyOut, ReportLineOut


class CashFlowOut(BaseModel):
    date_from: date
    date_to: date
    # How many bank and cash accounts the statement follows. Zero means none are set up.
    cash_accounts: int
    net_profit: MoneyOut
    # Each line is the cash effect of one account's change: positive brought cash in.
    operating: list[ReportLineOut]
    investing: list[ReportLineOut]
    financing: list[ReportLineOut]
    # Net profit plus the operating lines.
    total_operating: MoneyOut
    total_investing: MoneyOut
    total_financing: MoneyOut
    net_change: MoneyOut
    opening_cash: MoneyOut
    closing_cash: MoneyOut


class MonthOut(BaseModel):
    # The first day of the month.
    month: date
    income: MoneyOut
    expenses: MoneyOut


class DashboardOut(BaseModel):
    as_of: date
    # The total of the bank and cash accounts, and how many there are.
    cash: MoneyOut
    bank_accounts: int
    # Statement lines not yet matched to the books, over all bank accounts.
    unmatched_statement_lines: int
    # What customers owe, and the part of it that is past its due date.
    receivables: MoneyOut
    receivables_overdue: MoneyOut
    # What is owed to vendors, and the part of it that is past its due date.
    payables: MoneyOut
    payables_overdue: MoneyOut
    draft_invoices: int
    draft_bills: int
    draft_entries: int
    # The financial year that contains `as_of`, and its result so far.
    year_start: date
    income: MoneyOut
    expenses: MoneyOut
    net_profit: MoneyOut
    # The last six months, oldest first.
    months: list[MonthOut]
