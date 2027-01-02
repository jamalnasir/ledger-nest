"""Financial years and their monthly periods."""

import calendar
from datetime import date, timedelta

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ledger.common import Actor, audit
from app.ledger.models import FiscalYear, JournalEntry, Period, PeriodStatus
from app.ledger.schemas import FiscalYearOut, PeriodOut

MONTHS_IN_YEAR = 12


def add_months(day: date, months: int) -> date:
    """`day` must be the first of a month."""
    index = day.year * 12 + (day.month - 1) + months
    return date(index // 12, index % 12 + 1, 1)


def default_year_name(start: date) -> str:
    end = add_months(start, MONTHS_IN_YEAR) - timedelta(days=1)
    if start.year == end.year:
        return f"FY {start.year}"
    return f"FY {start.year}/{end.year % 100:02d}"


def to_period_out(period: Period) -> PeriodOut:
    return PeriodOut(
        id=period.id,
        name=period.name,
        start_date=period.start_date,
        end_date=period.end_date,
        status=period.status,
    )


def closing_entry(session: Session, year_id: int) -> JournalEntry | None:
    """The entry that closed the year and still stands, if there is one."""
    reversed_ids = select(JournalEntry.reverses_id).where(JournalEntry.reverses_id.is_not(None))
    return session.scalar(
        select(JournalEntry).where(
            JournalEntry.closes_fiscal_year_id == year_id,
            JournalEntry.reverses_id.is_(None),
            JournalEntry.id.not_in(reversed_ids),
        )
    )


def list_fiscal_years(session: Session) -> list[FiscalYearOut]:
    years = session.scalars(select(FiscalYear).order_by(FiscalYear.start_date.desc())).all()
    periods = session.scalars(select(Period).order_by(Period.start_date)).all()
    closing = {
        year.id: entry.id
        for year in years
        if year.closed_at is not None and (entry := closing_entry(session, year.id))
    }
    return [
        FiscalYearOut(
            id=year.id,
            name=year.name,
            start_date=year.start_date,
            end_date=year.end_date,
            closed=year.closed_at is not None,
            closing_entry_id=closing.get(year.id),
            periods=[to_period_out(p) for p in periods if p.fiscal_year_id == year.id],
        )
        for year in years
    ]


def create_fiscal_year(
    session: Session, actor: Actor, start: date, name: str | None = None, *, audited: bool = True
) -> FiscalYear:
    """Creates a year of twelve monthly periods.

    Years must follow one another without gaps, so every date between the first and the
    last year belongs to exactly one period.
    """
    if start.day != 1:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "A financial year must start on the first day of a month",
        )
    end = add_months(start, MONTHS_IN_YEAR) - timedelta(days=1)

    earliest, latest = session.execute(
        select(func.min(FiscalYear.start_date), func.max(FiscalYear.end_date))
    ).one()
    if earliest is not None:
        follows = start == latest + timedelta(days=1)
        precedes = end == earliest - timedelta(days=1)
        if not (follows or precedes):
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "Financial years must follow one another. The next year starts on "
                f"{latest + timedelta(days=1)}; an earlier year would start on "
                f"{add_months(earliest, -MONTHS_IN_YEAR)}.",
            )

    year = FiscalYear(name=name or default_year_name(start), start_date=start, end_date=end)
    session.add(year)
    session.flush()
    for month in range(MONTHS_IN_YEAR):
        period_start = add_months(start, month)
        session.add(
            Period(
                fiscal_year_id=year.id,
                name=f"{calendar.month_abbr[period_start.month]} {period_start.year}",
                start_date=period_start,
                end_date=add_months(period_start, 1) - timedelta(days=1),
            )
        )
    session.flush()
    if not audited:
        return year
    audit(
        session,
        actor,
        "fiscal_year.created",
        "fiscal_year",
        year.id,
        {"name": year.name, "start_date": str(start), "end_date": str(end)},
    )
    return year


def find_period(session: Session, day: date, *, lock: bool = False) -> Period | None:
    statement = select(Period).where(Period.start_date <= day, Period.end_date >= day)
    if lock:
        # A shared lock: posting waits for a close that is in progress, and the other way round.
        statement = statement.with_for_update(read=True)
    return session.scalar(statement)


# What each action needs the period to be, and what it becomes.
_TRANSITIONS: dict[str, tuple[tuple[PeriodStatus, ...], PeriodStatus]] = {
    "close": ((PeriodStatus.OPEN,), PeriodStatus.CLOSED),
    "reopen": ((PeriodStatus.CLOSED,), PeriodStatus.OPEN),
    "lock": ((PeriodStatus.OPEN, PeriodStatus.CLOSED), PeriodStatus.LOCKED),
}


def change_period_status(session: Session, actor: Actor, period_id: int, action: str) -> Period:
    period = session.scalar(select(Period).where(Period.id == period_id).with_for_update())
    if period is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Period not found")
    allowed_from, target = _TRANSITIONS[action]
    year = session.scalar(select(FiscalYear).where(FiscalYear.id == period.fiscal_year_id))
    if action == "reopen" and year is not None and year.closed_at is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"{year.name} is closed. Reopen the financial year before reopening its periods.",
        )
    if period.status not in allowed_from:
        detail = (
            f"{period.name} is locked and cannot be changed"
            if period.status is PeriodStatus.LOCKED
            else f"{period.name} is already {period.status.value}"
        )
        raise HTTPException(status.HTTP_409_CONFLICT, detail)
    audit(
        session,
        actor,
        f"period.{target.value}",
        "period",
        period.id,
        {"name": period.name, "status": {"from": period.status.value, "to": target.value}},
    )
    period.status = target
    return period
