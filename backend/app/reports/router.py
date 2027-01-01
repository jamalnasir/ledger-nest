from datetime import date

from fastapi import APIRouter, HTTPException, status

from app.core.db import utcnow
from app.reports import cash_flow, dashboard
from app.reports.schemas import CashFlowOut, DashboardOut
from app.tenancy.deps import TenantAccessDep

router = APIRouter(prefix="/reports", tags=["reports"])


def period(date_from: date | None, date_to: date | None) -> tuple[date, date]:
    """The dates asked for, or this calendar year so far."""
    today = utcnow().date()
    start, end = date_from or date(today.year, 1, 1), date_to or today
    if start > end:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "The start date is after the end date"
        )
    return start, end


@router.get("/cash-flow", response_model=CashFlowOut)
def get_cash_flow(
    access: TenantAccessDep, date_from: date | None = None, date_to: date | None = None
) -> CashFlowOut:
    """How cash changed between two dates (this calendar year so far if left out)."""
    start, end = period(date_from, date_to)
    return cash_flow.cash_flow(access.session, start, end)


@router.get("/dashboard", response_model=DashboardOut)
def get_dashboard(access: TenantAccessDep, as_of: date | None = None) -> DashboardOut:
    """Cash, what is owed both ways, this year's result and what needs attention.

    `as_of` is today where the user is; left out, it is today in UTC.
    """
    return dashboard.dashboard(access.session, as_of or utcnow().date())
