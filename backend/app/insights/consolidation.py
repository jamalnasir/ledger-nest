"""The books of several companies of one organisation added together."""

from datetime import date
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.insights.schemas import ConsolidationCompanyOut, ConsolidationOut, ConsolidationRowOut
from app.ledger.documents import money_places, round_money
from app.ledger.models import Account, AccountType
from app.ledger.reports import net_by_account
from app.tenancy.context import company_context
from app.tenancy.models import Company

ZERO = Decimal(0)
ONE = Decimal(1)
# Accounts usually read as credit balances: their sign is turned round for the report.
CREDIT_TYPES = (AccountType.LIABILITY, AccountType.EQUITY, AccountType.INCOME)
ORDER = list(AccountType)


def consolidate(
    session: Session,
    companies: list[Company],
    currency: str,
    date_from: date,
    date_to: date,
    rates: dict[str, Decimal],
) -> ConsolidationOut:
    """Adds up the balances of `companies` on `date_to`, account by account.

    Accounts are matched by code and type, since each company has its own chart. A
    company that keeps its books in another currency is converted at the rate given:
    one rate for everything, which is the simple way and not the one every standard
    asks for. Accounts marked as between companies of the group are shown but left out
    of the totals: what one company is owed by another is not owed to the group.
    """
    if not companies:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose at least one company")
    places = money_places(currency)
    rows: dict[tuple[int, str], ConsolidationRowOut] = {}
    out_companies = []
    for index, company in enumerate(companies):
        rate = ONE if company.base_currency == currency else rates.get(company.base_currency)
        if rate is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"Enter a rate for {company.base_currency}: {company.name} keeps its books in it",
            )
        with company_context(session, company.id):
            accounts = list(session.scalars(select(Account)))
            balances = net_by_account(session, date_to=date_to, include_closing=True)
            period = net_by_account(
                session, date_from=date_from, date_to=date_to, include_closing=False
            )
        profit = ZERO
        for account in accounts:
            sign = -1 if account.type in CREDIT_TYPES else 1
            if account.type in (AccountType.INCOME, AccountType.EXPENSE) and not (
                account.is_intercompany
            ):
                # Income is a credit and an expense a debit, so profit is minus their sum.
                profit -= period.get(account.id, ZERO)
            amount = round_money(sign * balances.get(account.id, ZERO) * rate, places)
            if not amount:
                continue
            key = (ORDER.index(account.type), account.code)
            row = rows.setdefault(
                key,
                ConsolidationRowOut(
                    code=account.code,
                    name=account.name,
                    type=account.type,
                    amounts=[ZERO] * len(companies),
                    total=ZERO,
                    eliminated=account.is_intercompany,
                ),
            )
            row.amounts[index] += amount
            row.total += amount
            # An account is between companies if any company marks it so.
            row.eliminated = row.eliminated or account.is_intercompany
        out_companies.append(
            ConsolidationCompanyOut(
                id=company.id,
                name=company.name,
                currency=company.base_currency,
                rate=rate,
                profit=round_money(profit * rate, places),
            )
        )
    ordered = [rows[key] for key in sorted(rows)]
    # Debit-side accounts between companies should equal the credit-side ones.
    difference = sum(
        (
            -row.total if row.type in CREDIT_TYPES else row.total
            for row in ordered
            if row.eliminated
        ),
        ZERO,
    )
    return ConsolidationOut(
        date_from=date_from,
        date_to=date_to,
        currency=currency,
        companies=out_companies,
        rows=ordered,
        totals={
            kind.value: sum(
                (row.total for row in ordered if row.type is kind and not row.eliminated), ZERO
            )
            for kind in AccountType
        },
        profit=sum((company.profit for company in out_companies), ZERO),
        elimination_difference=difference,
    )
