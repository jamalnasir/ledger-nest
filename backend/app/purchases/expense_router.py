from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from sqlalchemy.exc import IntegrityError

from app.audit.service import RequestInfo, RequestInfoDep
from app.ledger.common import Actor
from app.purchases import expenses
from app.purchases.expense_schemas import ExpenseIn, ExpenseOut, ExpensePageOut, VoidExpenseIn
from app.tenancy.deps import TenantAccess, require_level
from app.tenancy.models import Level

router = APIRouter(prefix="/purchases/expenses", tags=["purchases"])

TenantAccessDep = Annotated[TenantAccess, Depends(require_level("purchases", Level.VIEW))]
# An expense posts to the ledger as it is recorded, so it needs the right to post.
AccountantAccess = Annotated[TenantAccess, Depends(require_level("purchases", Level.POST))]


def _actor(access: TenantAccess, info: RequestInfo) -> Actor:
    return Actor(
        tenant_id=access.tenant.id,
        company_id=access.company.id,
        user_id=access.user.id,
        info=info,
        post_limit=access.post_limit,
    )


@router.get("", response_model=ExpensePageOut)
def list_expenses(
    access: TenantAccessDep,
    date_from: date | None = None,
    date_to: date | None = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ExpensePageOut:
    items, total = expenses.list_expenses(
        access.session, date_from=date_from, date_to=date_to, limit=limit, offset=offset
    )
    return ExpensePageOut(items=items, total=total)


@router.post("", response_model=ExpenseOut, status_code=status.HTTP_201_CREATED)
def record_expense(
    body: ExpenseIn,
    access: AccountantAccess,
    info: RequestInfoDep,
    response: Response,
    idempotency_key: Annotated[str | None, Header(min_length=1, max_length=100)] = None,
) -> ExpenseOut:
    """Records an expense and posts it to the ledger.

    Send an `Idempotency-Key` header to make a retry safe: a second request with the same
    key returns the expense the first one recorded (status 200) instead of another.
    """
    session = access.session
    body_hash = expenses.request_hash(body)

    def replay() -> ExpenseOut | None:
        if idempotency_key is None:
            return None
        existing = expenses.find_by_idempotency_key(session, idempotency_key)
        if existing is None:
            return None
        if existing.idempotency_hash != body_hash:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "This Idempotency-Key was already used for a different request",
            )
        response.status_code = status.HTTP_200_OK
        return expenses.to_expense_out(session, existing)

    if (earlier := replay()) is not None:
        return earlier
    try:
        expense = expenses.record_expense(
            session,
            _actor(access, info),
            body,
            idempotency_key=idempotency_key,
            idempotency_hash=body_hash,
        )
        session.commit()
    except IntegrityError:
        # Two requests with the same key arrived together and the other one won.
        session.rollback()
        if (earlier := replay()) is not None:
            return earlier
        raise
    return expenses.to_expense_out(session, expense)


@router.get("/{expense_id}", response_model=ExpenseOut)
def get_expense(expense_id: int, access: TenantAccessDep) -> ExpenseOut:
    return expenses.to_expense_out(access.session, expenses.get_expense(access.session, expense_id))


@router.post("/{expense_id}/void", response_model=ExpenseOut)
def void_expense(
    expense_id: int, body: VoidExpenseIn, access: AccountantAccess, info: RequestInfoDep
) -> ExpenseOut:
    expense = expenses.get_expense(access.session, expense_id, lock=True)
    expenses.void_expense(access.session, _actor(access, info), expense, body.entry_date)
    access.session.commit()
    return expenses.to_expense_out(access.session, expense)
