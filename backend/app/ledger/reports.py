"""Reports read straight from posted journal lines."""

from datetime import date
from decimal import Decimal

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ledger.accounts import to_account_out
from app.ledger.models import Account, AccountType, EntryStatus, JournalEntry, JournalLine
from app.ledger.schemas import (
    AccountLedgerOut,
    AccountTransactionOut,
    BalanceSheetOut,
    ProfitAndLossOut,
    ReportLineOut,
    TrialBalanceOut,
    TrialBalanceRowOut,
)

ZERO = Decimal(0)


def trial_balance(session: Session, as_of: date) -> TrialBalanceOut:
    """Each account's balance from all entries posted up to `as_of`.

    The balance is shown in the debit or the credit column, whichever side it falls on.
    The two columns always add up to the same amount.
    """
    sums = {
        account_id: (debit, credit)
        for account_id, debit, credit in session.execute(
            select(
                JournalLine.account_id, func.sum(JournalLine.debit), func.sum(JournalLine.credit)
            )
            .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
            .where(JournalEntry.status == EntryStatus.POSTED, JournalEntry.entry_date <= as_of)
            .group_by(JournalLine.account_id)
        )
    }
    rows: list[TrialBalanceRowOut] = []
    total_debit = total_credit = ZERO
    for account in session.scalars(select(Account).order_by(Account.code)):
        if account.id not in sums:
            continue
        debit, credit = sums[account.id]
        net = debit - credit
        row = TrialBalanceRowOut(
            account_id=account.id,
            code=account.code,
            name=account.name,
            type=account.type,
            debit=max(net, ZERO),
            credit=max(-net, ZERO),
        )
        rows.append(row)
        total_debit += row.debit
        total_credit += row.credit
    return TrialBalanceOut(
        as_of=as_of, rows=rows, total_debit=total_debit, total_credit=total_credit
    )


def account_ledger(
    session: Session, account: Account, date_from: date | None, date_to: date | None
) -> AccountLedgerOut:
    """The posted lines of one account with a running balance.

    Balances are positive on the account's normal side: debit for assets and expenses,
    credit for liabilities, equity and income.
    """
    sign = 1 if account.type.debit_normal else -1

    opening = ZERO
    if date_from is not None:
        debit, credit = session.execute(
            select(
                func.coalesce(func.sum(JournalLine.debit), 0),
                func.coalesce(func.sum(JournalLine.credit), 0),
            )
            .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
            .where(
                JournalLine.account_id == account.id,
                JournalEntry.status == EntryStatus.POSTED,
                JournalEntry.entry_date < date_from,
            )
        ).one()
        opening = sign * (Decimal(debit) - Decimal(credit))

    statement = (
        select(JournalLine, JournalEntry)
        .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
        .where(JournalLine.account_id == account.id, JournalEntry.status == EntryStatus.POSTED)
        .order_by(JournalEntry.entry_date, JournalEntry.number, JournalLine.line_no)
    )
    if date_from is not None:
        statement = statement.where(JournalEntry.entry_date >= date_from)
    if date_to is not None:
        statement = statement.where(JournalEntry.entry_date <= date_to)

    balance = opening
    transactions: list[AccountTransactionOut] = []
    for line, entry in session.execute(statement):
        balance += sign * (line.debit - line.credit)
        transactions.append(
            AccountTransactionOut(
                entry_id=entry.id,
                number=entry.number or 0,
                entry_date=entry.entry_date,
                description=line.description or entry.description,
                debit=line.debit,
                credit=line.credit,
                balance=balance,
            )
        )
    return AccountLedgerOut(
        account=to_account_out(account),
        date_from=date_from,
        date_to=date_to,
        opening_balance=opening,
        transactions=transactions,
        closing_balance=balance,
    )


def net_by_account(
    session: Session,
    *,
    date_from: date | None = None,
    date_to: date,
    include_closing: bool,
    branch_id: int | None = None,
    department_id: int | None = None,
) -> dict[int, Decimal]:
    """Debits less credits of each account, from posted entries in the date range.

    With a branch or department, only the lines tagged with it count.
    """
    statement = (
        select(JournalLine.account_id, func.sum(JournalLine.debit), func.sum(JournalLine.credit))
        .join(JournalEntry, JournalEntry.id == JournalLine.entry_id)
        .where(JournalEntry.status == EntryStatus.POSTED, JournalEntry.entry_date <= date_to)
        .group_by(JournalLine.account_id)
    )
    if date_from is not None:
        statement = statement.where(JournalEntry.entry_date >= date_from)
    if not include_closing:
        statement = statement.where(JournalEntry.closes_fiscal_year_id.is_(None))
    if branch_id is not None:
        statement = statement.where(JournalLine.branch_id == branch_id)
    if department_id is not None:
        statement = statement.where(JournalLine.department_id == department_id)
    return {account_id: debit - credit for account_id, debit, credit in session.execute(statement)}


def _lines(
    accounts: list[Account], net: dict[int, Decimal], type_: AccountType
) -> tuple[list[ReportLineOut], Decimal]:
    """The accounts of one type that have a balance, and their total."""
    sign = 1 if type_.debit_normal else -1
    lines = [
        ReportLineOut(
            account_id=account.id,
            code=account.code,
            name=account.name,
            amount=sign * net[account.id],
        )
        for account in accounts
        if account.type is type_ and net.get(account.id)
    ]
    return lines, sum((line.amount for line in lines), ZERO)


def profit_and_loss(
    session: Session,
    date_from: date,
    date_to: date,
    *,
    branch_id: int | None = None,
    department_id: int | None = None,
) -> ProfitAndLossOut:
    """Income and expenses between two dates, and the profit or loss they leave.

    Year-end closing entries are left out: they empty these accounts into retained
    earnings, and would make every closed year show a profit of zero.
    """
    accounts = list(session.scalars(select(Account).order_by(Account.code)))
    net = net_by_account(
        session,
        date_from=date_from,
        date_to=date_to,
        include_closing=False,
        branch_id=branch_id,
        department_id=department_id,
    )
    income, total_income = _lines(accounts, net, AccountType.INCOME)
    expenses, total_expenses = _lines(accounts, net, AccountType.EXPENSE)
    return ProfitAndLossOut(
        date_from=date_from,
        date_to=date_to,
        income=income,
        expenses=expenses,
        total_income=total_income,
        total_expenses=total_expenses,
        net_profit=total_income - total_expenses,
    )


def balance_sheet(session: Session, as_of: date) -> BalanceSheetOut:
    """What the organisation owns and owes on a date. Assets equal liabilities plus equity.

    Income and expense accounts are not listed. Whatever they hold (the profit or loss of
    years not closed yet) is shown as one equity line, `unclosed_earnings`.
    """
    accounts = list(session.scalars(select(Account).order_by(Account.code)))
    net = net_by_account(session, date_to=as_of, include_closing=True)
    assets, total_assets = _lines(accounts, net, AccountType.ASSET)
    liabilities, total_liabilities = _lines(accounts, net, AccountType.LIABILITY)
    equity, total_equity = _lines(accounts, net, AccountType.EQUITY)
    _, income = _lines(accounts, net, AccountType.INCOME)
    _, expenses = _lines(accounts, net, AccountType.EXPENSE)
    unclosed = income - expenses
    return BalanceSheetOut(
        as_of=as_of,
        assets=assets,
        liabilities=liabilities,
        equity=equity,
        unclosed_earnings=unclosed,
        total_assets=total_assets,
        total_liabilities=total_liabilities,
        total_equity=total_equity + unclosed,
    )
