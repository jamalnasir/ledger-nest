from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, StringConstraints
from sqlalchemy import select

from app.ai import assistant
from app.audit.service import RequestInfo, RequestInfoDep
from app.auth.deps import CurrentUser
from app.core.db import SessionDep, utcnow
from app.insights import accountant, anomalies, consolidation, forecast, recognition
from app.insights.schemas import (
    AnomalyOut,
    CancelIn,
    ClientOut,
    ConsolidationOut,
    ForecastOut,
    LatePayerOut,
    RecogniseIn,
    RecogniseOut,
    ScheduleIn,
    ScheduleOut,
)
from app.ledger.common import Actor
from app.tenancy.deps import TenantAccess, allowed_company_ids, require_level
from app.tenancy.models import Company, Level

router = APIRouter(tags=["insights"])

ReportsAccess = Annotated[TenantAccess, Depends(require_level("reports", Level.VIEW))]
SalesView = Annotated[TenantAccess, Depends(require_level("sales", Level.VIEW))]
# A schedule posts to the ledger when it is made, and so does recognising income.
SalesPost = Annotated[TenantAccess, Depends(require_level("sales", Level.POST))]


def _actor(access: TenantAccess, info: RequestInfo) -> Actor:
    return Actor(
        tenant_id=access.tenant.id,
        company_id=access.company.id,
        user_id=access.user.id,
        info=info,
        post_limit=access.post_limit,
    )


def _rates(text: str | None) -> dict[str, Decimal]:
    """Reads "EUR:1.1,GBP:1.27" into rates by currency."""
    rates: dict[str, Decimal] = {}
    for part in (text or "").split(","):
        if not part.strip():
            continue
        currency, _, value = part.partition(":")
        try:
            rate = Decimal(value.strip())
        except InvalidOperation:
            rate = Decimal(0)
        if len(currency.strip()) != 3 or rate <= 0:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "Give rates as EUR:1.10,GBP:1.27"
            )
        rates[currency.strip().upper()] = rate
    return rates


@router.get("/insights/consolidation", response_model=ConsolidationOut)
def get_consolidation(
    access: ReportsAccess,
    date_to: date | None = None,
    date_from: date | None = None,
    company_ids: Annotated[str | None, Query(description="Comma-separated; left out: all")] = None,
    rates: Annotated[
        str | None, Query(description="For other currencies: EUR:1.10,GBP:1.27")
    ] = None,
) -> ConsolidationOut:
    """The companies of the organisation added together, in the organisation's currency.

    Only companies the member may work in are included.
    """
    today = utcnow().date()
    date_to = date_to or today
    allowed = allowed_company_ids(access.session, access.membership.id)
    wanted = {int(part) for part in (company_ids or "").split(",") if part.strip().isdigit()}
    companies = [
        company
        for company in access.session.scalars(select(Company).order_by(Company.id))
        if (not allowed or company.id in allowed) and (not wanted or company.id in wanted)
    ]
    return consolidation.consolidate(
        access.session,
        companies,
        access.tenant.base_currency,
        date_from or date(date_to.year, 1, 1),
        date_to,
        _rates(rates),
    )


@router.get("/insights/forecast", response_model=ForecastOut)
def get_forecast(
    access: ReportsAccess, weeks: Annotated[int, Query(ge=1, le=52)] = 12
) -> ForecastOut:
    """Cash expected week by week, from what is in the books."""
    return forecast.cash_forecast(access.session, utcnow().date(), weeks)


@router.get("/insights/late-payers", response_model=list[LatePayerOut])
def get_late_payers(access: ReportsAccess) -> list[LatePayerOut]:
    return forecast.late_payers(access.session, utcnow().date())


@router.get("/insights/anomalies", response_model=list[AnomalyOut])
def get_anomalies(
    access: ReportsAccess, days: Annotated[int, Query(ge=1, le=366)] = 90
) -> list[AnomalyOut]:
    """Entries of the last days that a rule found worth a second look."""
    return anomalies.find_anomalies(access.session, utcnow().date(), days)


class QuestionIn(BaseModel):
    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=3, max_length=500)]


class AnswerOut(BaseModel):
    answer: str
    # The names of the figures the answer rests on.
    figures_used: list[str]


@router.post("/insights/assistant", response_model=AnswerOut)
def ask_assistant(body: QuestionIn, access: ReportsAccess, info: RequestInfoDep) -> AnswerOut:
    """Answers a question about the books, using the company's AI provider.

    The model is sent a summary of the company's figures with the question, and nothing
    else. AI must be connected and allowed for the company.
    """
    answer, used = assistant.ask(
        access.session, _actor(access, info), body.question, utcnow().date()
    )
    access.session.commit()
    return AnswerOut(answer=answer, figures_used=used)


@router.get("/revenue-schedules", response_model=list[ScheduleOut])
def list_schedules(access: SalesView) -> list[ScheduleOut]:
    return recognition.list_schedules(access.session)


@router.post("/revenue-schedules", response_model=ScheduleOut, status_code=status.HTTP_201_CREATED)
def create_schedule(body: ScheduleIn, access: SalesPost, info: RequestInfoDep) -> ScheduleOut:
    schedule = recognition.create_schedule(access.session, _actor(access, info), body)
    access.session.commit()
    return recognition.schedules_out(access.session, [schedule])[0]


@router.post("/revenue-schedules/recognise", response_model=RecogniseOut)
def recognise(body: RecogniseIn, access: SalesPost, info: RequestInfoDep) -> RecogniseOut:
    """Releases what every schedule has earned up to a month end."""
    out = recognition.recognise(access.session, _actor(access, info), body.period_end)
    access.session.commit()
    return out


@router.post("/revenue-schedules/{schedule_id}/cancel", response_model=ScheduleOut)
def cancel_schedule(
    schedule_id: int, body: CancelIn, access: SalesPost, info: RequestInfoDep
) -> ScheduleOut:
    schedule = recognition.get_schedule(access.session, schedule_id, lock=True)
    recognition.cancel(access.session, _actor(access, info), schedule, body.entry_date)
    access.session.commit()
    return recognition.schedules_out(access.session, [schedule])[0]


@router.get("/accountant/clients", response_model=list[ClientOut])
def list_clients(user: CurrentUser, session: SessionDep) -> list[ClientOut]:
    """Every organisation the person signed in belongs to, with what needs attention.

    It needs no organisation to be chosen: it is the screen to choose one from.
    """
    return accountant.clients(session, user, utcnow().date())
