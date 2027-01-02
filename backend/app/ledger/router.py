from datetime import date
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.audit.service import RequestInfo, RequestInfoDep
from app.core.db import utcnow
from app.ledger import accounts, closing, dimensions, journals, numbering, opening, periods, reports
from app.ledger.common import Actor
from app.ledger.models import Branch, Department, EntryStatus
from app.ledger.schemas import (
    AccountCreateIn,
    AccountLedgerOut,
    AccountOut,
    AccountUpdateIn,
    BalanceSheetOut,
    DimensionIn,
    DimensionOut,
    FiscalYearCloseIn,
    FiscalYearCreateIn,
    FiscalYearOut,
    JournalEntryCreateIn,
    JournalEntryIn,
    JournalEntryOut,
    JournalPageOut,
    NumberingIn,
    NumberingOut,
    OpeningBalancesIn,
    OpeningBalancesOut,
    PeriodOut,
    ProfitAndLossOut,
    ReverseIn,
    TrialBalanceOut,
)
from app.tenancy.deps import TenantAccess, require_level
from app.tenancy.models import Level

router = APIRouter(prefix="/ledger", tags=["general ledger"])

# What a member needs in this module: to read, to prepare records, to post, to administer.
TenantAccessDep = Annotated[TenantAccess, Depends(require_level("ledger", Level.VIEW))]
ClerkAccess = Annotated[TenantAccess, Depends(require_level("ledger", Level.DRAFT))]
AccountantAccess = Annotated[TenantAccess, Depends(require_level("ledger", Level.POST))]
AdminAccess = Annotated[TenantAccess, Depends(require_level("ledger", Level.ADMIN))]
# The financial statements are read with the reports module's permission.
ReportsAccess = Annotated[TenantAccess, Depends(require_level("reports", Level.VIEW))]


def _actor(access: TenantAccess, info: RequestInfo) -> Actor:
    return Actor(
        tenant_id=access.tenant.id,
        company_id=access.company.id,
        user_id=access.user.id,
        info=info,
        post_limit=access.post_limit,
    )


# --- Chart of accounts ---------------------------------------------------------------


@router.get("/accounts", response_model=list[AccountOut])
def list_accounts(access: TenantAccessDep) -> list[AccountOut]:
    return [accounts.to_account_out(a) for a in accounts.list_accounts(access.session)]


@router.post("/accounts", response_model=AccountOut, status_code=status.HTTP_201_CREATED)
def create_account(
    body: AccountCreateIn, access: AccountantAccess, info: RequestInfoDep
) -> AccountOut:
    account = accounts.create_account(access.session, _actor(access, info), body)
    access.session.commit()
    return accounts.to_account_out(account)


@router.post("/accounts/defaults", response_model=list[AccountOut])
def add_default_accounts(access: AccountantAccess) -> list[AccountOut]:
    """Adds the default chart of accounts to an organisation that has none."""
    accounts.create_default_accounts(access.session)
    access.session.commit()
    return [accounts.to_account_out(a) for a in accounts.list_accounts(access.session)]


@router.patch("/accounts/{account_id}", response_model=AccountOut)
def update_account(
    account_id: int, body: AccountUpdateIn, access: AccountantAccess, info: RequestInfoDep
) -> AccountOut:
    account = accounts.get_account(access.session, account_id, lock=True)
    accounts.update_account(access.session, _actor(access, info), account, body)
    access.session.commit()
    return accounts.to_account_out(account)


@router.delete("/accounts/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_account(account_id: int, access: AccountantAccess, info: RequestInfoDep) -> None:
    account = accounts.get_account(access.session, account_id, lock=True)
    accounts.delete_account(access.session, _actor(access, info), account)
    access.session.commit()


@router.get("/accounts/{account_id}/transactions", response_model=AccountLedgerOut)
def account_transactions(
    account_id: int,
    access: TenantAccessDep,
    date_from: date | None = None,
    date_to: date | None = None,
) -> AccountLedgerOut:
    """The posted lines of one account, with a running balance."""
    account = accounts.get_account(access.session, account_id)
    return reports.account_ledger(access.session, account, date_from, date_to)


# --- Financial years and periods -----------------------------------------------------


@router.get("/fiscal-years", response_model=list[FiscalYearOut])
def list_fiscal_years(access: TenantAccessDep) -> list[FiscalYearOut]:
    return periods.list_fiscal_years(access.session)


@router.post(
    "/fiscal-years", response_model=list[FiscalYearOut], status_code=status.HTTP_201_CREATED
)
def create_fiscal_year(
    body: FiscalYearCreateIn, access: AdminAccess, info: RequestInfoDep
) -> list[FiscalYearOut]:
    periods.create_fiscal_year(access.session, _actor(access, info), body.start_date, body.name)
    access.session.commit()
    return periods.list_fiscal_years(access.session)


@router.post("/fiscal-years/{year_id}/close", response_model=list[FiscalYearOut])
def close_fiscal_year(
    year_id: int, body: FiscalYearCloseIn, access: AdminAccess, info: RequestInfoDep
) -> list[FiscalYearOut]:
    """Moves the year's profit or loss to retained earnings and closes its periods."""
    closing.close_fiscal_year(
        access.session, _actor(access, info), year_id, body.retained_earnings_account_id
    )
    access.session.commit()
    return periods.list_fiscal_years(access.session)


@router.post("/fiscal-years/{year_id}/reopen", response_model=list[FiscalYearOut])
def reopen_fiscal_year(
    year_id: int, access: AdminAccess, info: RequestInfoDep
) -> list[FiscalYearOut]:
    """Undoes a year-end closing by reversing its closing entry."""
    closing.reopen_fiscal_year(access.session, _actor(access, info), year_id)
    access.session.commit()
    return periods.list_fiscal_years(access.session)


@router.post("/periods/{period_id}/{action}", response_model=PeriodOut)
def change_period(
    period_id: int,
    action: Literal["close", "reopen", "lock"],
    access: AdminAccess,
    info: RequestInfoDep,
) -> PeriodOut:
    """Close a period, reopen a closed one, or lock it for good."""
    period = periods.change_period_status(access.session, _actor(access, info), period_id, action)
    access.session.commit()
    return periods.to_period_out(period)


# --- Journal entries -----------------------------------------------------------------


def _require_accountant(access: TenantAccess) -> None:
    if access.level("ledger") < Level.POST:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role does not let you post")


@router.get("/journal-entries", response_model=JournalPageOut)
def list_journal_entries(
    access: TenantAccessDep,
    entry_status: Annotated[EntryStatus | None, Query(alias="status")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> JournalPageOut:
    items, total = journals.list_entries(
        access.session, entry_status=entry_status, limit=limit, offset=offset
    )
    return JournalPageOut(items=items, total=total)


@router.post(
    "/journal-entries", response_model=JournalEntryOut, status_code=status.HTTP_201_CREATED
)
def create_journal_entry(
    body: JournalEntryCreateIn,
    access: ClerkAccess,
    info: RequestInfoDep,
    response: Response,
    idempotency_key: Annotated[str | None, Header(min_length=1, max_length=100)] = None,
) -> JournalEntryOut:
    """Creates a draft, or with `post: true` a posted entry.

    Send an `Idempotency-Key` header to make a retry safe: a second request with the same
    key returns the entry the first one created (status 200) instead of creating another.
    """
    session = access.session
    if body.post:
        _require_accountant(access)
    body_hash = journals.request_hash(body)

    def replay() -> JournalEntryOut | None:
        if idempotency_key is None:
            return None
        existing = journals.find_by_idempotency_key(session, idempotency_key)
        if existing is None:
            return None
        if existing.idempotency_hash != body_hash:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "This Idempotency-Key was already used for a different request",
            )
        response.status_code = status.HTTP_200_OK
        return journals.to_entry_out(session, existing)

    if (earlier := replay()) is not None:
        return earlier

    actor = _actor(access, info)
    try:
        entry = journals.create_draft(
            session, actor, body, idempotency_key=idempotency_key, idempotency_hash=body_hash
        )
        if body.post:
            journals.post_entry(session, actor, entry)
        session.commit()
    except IntegrityError:
        # Two requests with the same key arrived together and the other one won.
        session.rollback()
        if (earlier := replay()) is not None:
            return earlier
        raise
    return journals.to_entry_out(session, entry)


@router.get("/journal-entries/{entry_id}", response_model=JournalEntryOut)
def get_journal_entry(entry_id: int, access: TenantAccessDep) -> JournalEntryOut:
    return journals.to_entry_out(access.session, journals.get_entry(access.session, entry_id))


@router.put("/journal-entries/{entry_id}", response_model=JournalEntryOut)
def update_journal_entry(
    entry_id: int, body: JournalEntryIn, access: ClerkAccess
) -> JournalEntryOut:
    """Replaces a draft. Posted entries cannot be changed."""
    entry = journals.get_entry(access.session, entry_id, lock=True)
    journals.update_draft(access.session, entry, body)
    access.session.commit()
    return journals.to_entry_out(access.session, entry)


@router.delete("/journal-entries/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_journal_entry(entry_id: int, access: ClerkAccess) -> None:
    """Deletes a draft. Posted entries cannot be deleted."""
    entry = journals.get_entry(access.session, entry_id, lock=True)
    journals.delete_draft(access.session, entry)
    access.session.commit()


@router.post("/journal-entries/{entry_id}/post", response_model=JournalEntryOut)
def post_journal_entry(
    entry_id: int, access: AccountantAccess, info: RequestInfoDep
) -> JournalEntryOut:
    entry = journals.get_entry(access.session, entry_id, lock=True)
    journals.post_entry(access.session, _actor(access, info), entry)
    access.session.commit()
    return journals.to_entry_out(access.session, entry)


@router.post(
    "/journal-entries/{entry_id}/reverse",
    response_model=JournalEntryOut,
    status_code=status.HTTP_201_CREATED,
)
def reverse_journal_entry(
    entry_id: int, body: ReverseIn, access: AccountantAccess, info: RequestInfoDep
) -> JournalEntryOut:
    """Posts a new entry that cancels this one. The original stays as it is."""
    session = access.session
    entry = journals.get_entry(session, entry_id, lock=True)
    try:
        reversal = journals.reverse_entry(
            session, _actor(access, info), entry, body.entry_date, body.description
        )
        session.commit()
    except IntegrityError:
        # Two reversals of the same entry arrived together and the other one won.
        session.rollback()
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This entry has already been reversed"
        ) from None
    return journals.to_entry_out(session, reversal)


# --- Reports -------------------------------------------------------------------------


@router.get("/trial-balance", response_model=TrialBalanceOut)
def get_trial_balance(access: ReportsAccess, as_of: date | None = None) -> TrialBalanceOut:
    """Account balances from all entries posted up to `as_of` (today if left out)."""
    return reports.trial_balance(access.session, as_of or utcnow().date())


@router.get("/profit-and-loss", response_model=ProfitAndLossOut)
def get_profit_and_loss(
    access: ReportsAccess,
    date_from: date | None = None,
    date_to: date | None = None,
    branch_id: int | None = None,
    department_id: int | None = None,
) -> ProfitAndLossOut:
    """Income, expenses and profit between two dates (this calendar year so far if left
    out), for the whole company or for one branch or department.
    """
    today = utcnow().date()
    start, end = date_from or date(today.year, 1, 1), date_to or today
    if start > end:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "The start date is after the end date"
        )
    return reports.profit_and_loss(
        access.session, start, end, branch_id=branch_id, department_id=department_id
    )


@router.get("/balance-sheet", response_model=BalanceSheetOut)
def get_balance_sheet(access: ReportsAccess, as_of: date | None = None) -> BalanceSheetOut:
    """Assets, liabilities and equity on `as_of` (today if left out)."""
    return reports.balance_sheet(access.session, as_of or utcnow().date())


# --- Branches and departments --------------------------------------------------------


def _dimension_routes(path: str, model: dimensions.Dimension) -> None:
    """The same five routes for branches and for departments."""

    @router.get(f"/{path}", response_model=list[DimensionOut], name=f"list_{path}")
    def list_rows(access: TenantAccessDep) -> list[DimensionOut]:
        return dimensions.list_all(access.session, model)

    @router.post(
        f"/{path}",
        response_model=DimensionOut,
        status_code=status.HTTP_201_CREATED,
        name=f"create_{path}",
    )
    def create_row(
        body: DimensionIn, access: AccountantAccess, info: RequestInfoDep
    ) -> DimensionOut:
        created = dimensions.create(access.session, _actor(access, info), model, body)
        access.session.commit()
        return created

    @router.put(f"/{path}/{{row_id}}", response_model=DimensionOut, name=f"update_{path}")
    def update_row(
        row_id: int, body: DimensionIn, access: AccountantAccess, info: RequestInfoDep
    ) -> DimensionOut:
        updated = dimensions.update(access.session, _actor(access, info), model, row_id, body)
        access.session.commit()
        return updated

    @router.delete(
        f"/{path}/{{row_id}}", status_code=status.HTTP_204_NO_CONTENT, name=f"delete_{path}"
    )
    def delete_row(row_id: int, access: AccountantAccess, info: RequestInfoDep) -> None:
        dimensions.delete(access.session, _actor(access, info), model, row_id)
        access.session.commit()


_dimension_routes("branches", Branch)
_dimension_routes("departments", Department)


# --- Document numbers ----------------------------------------------------------------


@router.get("/numbering", response_model=list[NumberingOut])
def get_numbering(access: TenantAccessDep) -> list[NumberingOut]:
    """How each kind of document is numbered in this company."""
    return numbering.list_numbering(access.session)


@router.put("/numbering", response_model=list[NumberingOut])
def put_numbering(
    body: list[NumberingIn], access: AdminAccess, info: RequestInfoDep
) -> list[NumberingOut]:
    updated = numbering.update_numbering(access.session, _actor(access, info), body)
    access.session.commit()
    return updated


# --- Opening balances ----------------------------------------------------------------


def _opening_out(session: Session) -> OpeningBalancesOut:
    entries = opening.existing(session)
    entry = entries[0] if entries else None
    return OpeningBalancesOut(
        entry_id=entry.id if entry else None,
        entry_number=entry.number if entry else None,
        as_of=entry.entry_date if entry else None,
    )


@router.get("/opening-balances", response_model=OpeningBalancesOut)
def get_opening_balances(access: TenantAccessDep) -> OpeningBalancesOut:
    return _opening_out(access.session)


@router.post(
    "/opening-balances", response_model=OpeningBalancesOut, status_code=status.HTTP_201_CREATED
)
def post_opening_balances(
    body: OpeningBalancesIn, access: AccountantAccess, info: RequestInfoDep
) -> OpeningBalancesOut:
    """Enters what every account held when the company started keeping its books here."""
    opening.post_opening_balances(access.session, _actor(access, info), body)
    access.session.commit()
    return _opening_out(access.session)
