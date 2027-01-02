"""Budgets and the comparison of a budget with what happened."""

from datetime import date
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.budgets.models import Budget, BudgetLine
from app.budgets.schemas import (
    BudgetCreateIn,
    BudgetIn,
    BudgetLineOut,
    BudgetOut,
    BudgetPeriodOut,
    BudgetReportOut,
    BudgetReportRowOut,
    BudgetSummaryOut,
)
from app.ledger.common import Actor, audit
from app.ledger.models import Account, AccountType, FiscalYear, Period
from app.ledger.reports import net_by_account

ZERO = Decimal(0)
BUDGETED = (AccountType.INCOME, AccountType.EXPENSE)


def get_budget(session: Session, budget_id: int, *, lock: bool = False) -> Budget:
    statement = select(Budget).where(Budget.id == budget_id)
    if lock:
        statement = statement.with_for_update()
    budget = session.scalar(statement)
    if budget is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Budget not found")
    return budget


def _year(session: Session, year_id: int) -> FiscalYear:
    year = session.scalar(select(FiscalYear).where(FiscalYear.id == year_id))
    if year is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Financial year not found")
    return year


def _periods(session: Session, year_id: int) -> list[Period]:
    return list(
        session.scalars(
            select(Period).where(Period.fiscal_year_id == year_id).order_by(Period.start_date)
        )
    )


def _accounts(session: Session) -> dict[int, Account]:
    accounts = session.scalars(select(Account).where(Account.type.in_(BUDGETED)))
    return {account.id: account for account in accounts}


def _check_name(session: Session, name: str, year_id: int, except_id: int | None = None) -> None:
    existing = session.scalar(
        select(Budget.id).where(Budget.name == name, Budget.fiscal_year_id == year_id)
    )
    if existing is not None and existing != except_id:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"This year already has a budget named {name}"
        )


def _summary(session: Session, budget: Budget, accounts: dict[int, Account]) -> dict:  # type: ignore[type-arg]
    totals = {AccountType.INCOME: ZERO, AccountType.EXPENSE: ZERO}
    for line in budget.lines:
        account = accounts.get(line.account_id)
        if account is not None:
            totals[account.type] += line.amount
    return {
        "id": budget.id,
        "name": budget.name,
        "fiscal_year_id": budget.fiscal_year_id,
        "fiscal_year_name": _year(session, budget.fiscal_year_id).name,
        "notes": budget.notes,
        "total_income": totals[AccountType.INCOME],
        "total_expenses": totals[AccountType.EXPENSE],
    }


def list_budgets(session: Session) -> list[BudgetSummaryOut]:
    accounts = _accounts(session)
    budgets = session.scalars(select(Budget).order_by(Budget.fiscal_year_id.desc(), Budget.name))
    return [BudgetSummaryOut(**_summary(session, budget, accounts)) for budget in budgets]


def to_budget_out(session: Session, budget: Budget) -> BudgetOut:
    periods = _periods(session, budget.fiscal_year_id)
    position = {period.id: index for index, period in enumerate(periods)}
    amounts: dict[int, list[Decimal]] = {}
    for line in budget.lines:
        if line.period_id in position:
            row = amounts.setdefault(line.account_id, [ZERO] * len(periods))
            row[position[line.period_id]] = line.amount
    return BudgetOut(
        **_summary(session, budget, _accounts(session)),
        periods=[
            BudgetPeriodOut(id=p.id, name=p.name, start_date=p.start_date, end_date=p.end_date)
            for p in periods
        ],
        lines=[
            BudgetLineOut(account_id=account_id, amounts=row) for account_id, row in amounts.items()
        ],
    )


def create_budget(session: Session, actor: Actor, body: BudgetCreateIn) -> Budget:
    _year(session, body.fiscal_year_id)
    _check_name(session, body.name, body.fiscal_year_id)
    budget = Budget(name=body.name, fiscal_year_id=body.fiscal_year_id, notes=body.notes or None)
    session.add(budget)
    session.flush()
    audit(session, actor, "budget.created", "budget", budget.id, {"name": budget.name})
    return budget


def update_budget(session: Session, actor: Actor, budget: Budget, body: BudgetIn) -> Budget:
    """Renames a budget and replaces all its amounts."""
    _check_name(session, body.name, budget.fiscal_year_id, budget.id)
    periods = _periods(session, budget.fiscal_year_id)
    accounts = _accounts(session)
    seen: set[int] = set()
    lines = []
    for row in body.lines:
        account = accounts.get(row.account_id)
        if account is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "A budget is made for income and expense accounts only",
            )
        if row.account_id in seen:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"{account.code} {account.name} is in the budget twice",
            )
        seen.add(row.account_id)
        if len(row.amounts) != len(periods):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"Give {len(periods)} amounts for each account, one for each period of the year",
            )
        lines += [
            BudgetLine(account_id=account.id, period_id=period.id, amount=amount)
            for period, amount in zip(periods, row.amounts, strict=True)
            if amount
        ]
    budget.name, budget.notes = body.name, body.notes or None
    budget.lines.clear()
    session.flush()
    budget.lines.extend(lines)
    session.flush()
    audit(session, actor, "budget.updated", "budget", budget.id, {"name": budget.name})
    return budget


def delete_budget(session: Session, actor: Actor, budget: Budget) -> None:
    audit(session, actor, "budget.deleted", "budget", budget.id, {"name": budget.name})
    session.delete(budget)


def report(session: Session, budget: Budget, date_to: date | None) -> BudgetReportOut:
    """The budget next to what the ledger shows, from the start of the year to `date_to`.

    The budget counts every period that has ended by then, and the one `date_to` falls
    in. Year-end closing entries are left out, as on the profit and loss statement.
    """
    year = _year(session, budget.fiscal_year_id)
    through = min(date_to or year.end_date, year.end_date)
    counted = {p.id for p in _periods(session, year.id) if p.start_date <= through}
    planned: dict[int, Decimal] = {}
    for line in budget.lines:
        if line.period_id in counted:
            planned[line.account_id] = planned.get(line.account_id, ZERO) + line.amount
    net = net_by_account(session, date_from=year.start_date, date_to=through, include_closing=False)
    rows = []
    for account in sorted(_accounts(session).values(), key=lambda a: a.code):
        # Income is a credit balance, so its sign is turned round.
        balance = net.get(account.id, ZERO)
        actual = -balance if account.type is AccountType.INCOME else balance
        budgeted = planned.get(account.id, ZERO)
        if actual or budgeted:
            rows.append(
                BudgetReportRowOut(
                    account_id=account.id,
                    code=account.code,
                    name=account.name,
                    type=account.type,
                    budget=budgeted,
                    actual=actual,
                    difference=actual - budgeted,
                )
            )

    def total(kind: AccountType, field: str) -> Decimal:
        return sum((getattr(row, field) for row in rows if row.type is kind), ZERO)

    income_budget, income_actual = (
        total(AccountType.INCOME, "budget"),
        total(AccountType.INCOME, "actual"),
    )
    expense_budget = total(AccountType.EXPENSE, "budget")
    expense_actual = total(AccountType.EXPENSE, "actual")
    return BudgetReportOut(
        budget_id=budget.id,
        budget_name=budget.name,
        date_from=year.start_date,
        date_to=through,
        rows=rows,
        income_budget=income_budget,
        income_actual=income_actual,
        expense_budget=expense_budget,
        expense_actual=expense_actual,
        profit_budget=income_budget - expense_budget,
        profit_actual=income_actual - expense_actual,
    )
