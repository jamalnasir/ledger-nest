"""The cash flow statement, by the indirect method."""

from datetime import date, timedelta
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.banking.accounts import bank_ledger_account_ids
from app.ledger.models import Account, AccountType, CashFlowSection
from app.ledger.reports import net_by_account
from app.ledger.schemas import ReportLineOut
from app.reports.schemas import CashFlowOut

ZERO = Decimal(0)
_RESULT_TYPES = (AccountType.INCOME, AccountType.EXPENSE)


def _section(account: Account) -> CashFlowSection:
    if account.cash_flow is not None:
        return account.cash_flow
    if account.type is AccountType.EQUITY:
        return CashFlowSection.FINANCING
    return CashFlowSection.OPERATING


def cash_flow(session: Session, date_from: date, date_to: date) -> CashFlowOut:
    """Explains how cash changed between two dates.

    Cash is the balance of the ledger accounts linked to bank accounts. The statement
    starts from net profit and adds the change in every other balance sheet account: a
    rise in what customers owe used cash, a rise in what is owed to vendors kept cash.
    Because every entry balances, the three sections always add up to the change in cash.

    Year-end closing entries are left out, as in the profit and loss report.
    """
    cash_ids = bank_ledger_account_ids(session)
    before = net_by_account(session, date_to=date_from - timedelta(days=1), include_closing=False)
    upto = net_by_account(session, date_to=date_to, include_closing=False)

    lines: dict[CashFlowSection, list[ReportLineOut]] = {section: [] for section in CashFlowSection}
    net_profit = ZERO
    for account in session.scalars(select(Account).order_by(Account.code)):
        # Debits less credits, so a rise in an asset is positive and uses cash.
        change = upto.get(account.id, ZERO) - before.get(account.id, ZERO)
        if account.id in cash_ids or not change:
            continue
        if account.type in _RESULT_TYPES:
            net_profit -= change
            continue
        lines[_section(account)].append(
            ReportLineOut(
                account_id=account.id, code=account.code, name=account.name, amount=-change
            )
        )

    def total(section: CashFlowSection) -> Decimal:
        return sum((line.amount for line in lines[section]), ZERO)

    operating = net_profit + total(CashFlowSection.OPERATING)
    investing, financing = total(CashFlowSection.INVESTING), total(CashFlowSection.FINANCING)
    return CashFlowOut(
        date_from=date_from,
        date_to=date_to,
        cash_accounts=len(cash_ids),
        net_profit=net_profit,
        operating=lines[CashFlowSection.OPERATING],
        investing=lines[CashFlowSection.INVESTING],
        financing=lines[CashFlowSection.FINANCING],
        total_operating=operating,
        total_investing=investing,
        total_financing=financing,
        net_change=operating + investing + financing,
        opening_cash=sum((before.get(i, ZERO) for i in cash_ids), ZERO),
        closing_cash=sum((upto.get(i, ZERO) for i in cash_ids), ZERO),
    )
