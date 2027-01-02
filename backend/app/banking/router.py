from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Query, status

from app.audit.service import RequestInfo, RequestInfoDep
from app.banking import accounts, reconciliation, statements
from app.banking.schemas import (
    BankAccountIn,
    BankAccountOut,
    CreateEntryIn,
    LedgerItemOut,
    MatchIn,
    ReconciliationIn,
    ReconciliationOut,
    ReconciliationReportOut,
    StatementImportIn,
    StatementImportOut,
    StatementLineIn,
    StatementLineOut,
    StatementPageOut,
)
from app.core.db import utcnow
from app.ledger.common import Actor
from app.tenancy.deps import TenantAccess, require_level
from app.tenancy.models import Level

router = APIRouter(prefix="/banking", tags=["banking"])

# What a member needs in this module: to read, to prepare records, to post, to administer.
TenantAccessDep = Annotated[TenantAccess, Depends(require_level("banking", Level.VIEW))]
ClerkAccess = Annotated[TenantAccess, Depends(require_level("banking", Level.DRAFT))]
AccountantAccess = Annotated[TenantAccess, Depends(require_level("banking", Level.POST))]
AdminAccess = Annotated[TenantAccess, Depends(require_level("banking", Level.ADMIN))]


def _actor(access: TenantAccess, info: RequestInfo) -> Actor:
    return Actor(
        tenant_id=access.tenant.id,
        company_id=access.company.id,
        user_id=access.user.id,
        info=info,
        post_limit=access.post_limit,
    )


# --- Bank accounts -------------------------------------------------------------------


@router.get("/accounts", response_model=list[BankAccountOut])
def list_bank_accounts(access: TenantAccessDep) -> list[BankAccountOut]:
    return accounts.list_bank_accounts(access.session)


@router.post("/accounts", response_model=BankAccountOut, status_code=status.HTTP_201_CREATED)
def create_bank_account(
    body: BankAccountIn, access: AccountantAccess, info: RequestInfoDep
) -> BankAccountOut:
    bank_account = accounts.create_bank_account(access.session, _actor(access, info), body)
    access.session.commit()
    return accounts.to_bank_account_out(access.session, bank_account)


@router.get("/accounts/{bank_account_id}", response_model=BankAccountOut)
def get_bank_account(bank_account_id: int, access: TenantAccessDep) -> BankAccountOut:
    bank_account = accounts.get_bank_account(access.session, bank_account_id)
    return accounts.to_bank_account_out(access.session, bank_account)


@router.put("/accounts/{bank_account_id}", response_model=BankAccountOut)
def update_bank_account(
    bank_account_id: int, body: BankAccountIn, access: AccountantAccess, info: RequestInfoDep
) -> BankAccountOut:
    bank_account = accounts.get_bank_account(access.session, bank_account_id, lock=True)
    accounts.update_bank_account(access.session, _actor(access, info), bank_account, body)
    access.session.commit()
    return accounts.to_bank_account_out(access.session, bank_account)


@router.delete("/accounts/{bank_account_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_bank_account(
    bank_account_id: int, access: AccountantAccess, info: RequestInfoDep
) -> None:
    bank_account = accounts.get_bank_account(access.session, bank_account_id, lock=True)
    accounts.delete_bank_account(access.session, _actor(access, info), bank_account)
    access.session.commit()


# --- Statement lines -----------------------------------------------------------------


@router.get("/accounts/{bank_account_id}/statement-lines", response_model=StatementPageOut)
def list_statement_lines(
    bank_account_id: int,
    access: TenantAccessDep,
    unmatched: bool = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> StatementPageOut:
    accounts.get_bank_account(access.session, bank_account_id)
    items, total = statements.list_lines(
        access.session, bank_account_id, unmatched_only=unmatched, limit=limit, offset=offset
    )
    return StatementPageOut(items=items, total=total)


@router.post(
    "/accounts/{bank_account_id}/statement-lines",
    response_model=StatementImportOut,
    status_code=status.HTTP_201_CREATED,
)
def add_statement_line(
    bank_account_id: int, body: StatementLineIn, access: ClerkAccess, info: RequestInfoDep
) -> StatementImportOut:
    """Adds one statement line by hand, for a statement that cannot be imported."""
    bank_account = accounts.get_bank_account(access.session, bank_account_id, lock=True)
    if body.amount == 0:
        raise statements.invalid("The amount cannot be zero")
    result = statements.add_lines(
        access.session, _actor(access, info), bank_account, [body], skip_duplicates=False
    )
    if result.locked:
        raise statements.invalid("That date is already reconciled, so no line can be added to it")
    access.session.commit()
    return result


@router.post("/accounts/{bank_account_id}/import", response_model=StatementImportOut)
def import_statement(
    bank_account_id: int, body: StatementImportIn, access: ClerkAccess, info: RequestInfoDep
) -> StatementImportOut:
    """Imports a bank's CSV export. Lines imported before are skipped."""
    bank_account = accounts.get_bank_account(access.session, bank_account_id, lock=True)
    lines = statements.parse_csv(body.csv_text, body.date_format)
    result = statements.add_lines(
        access.session, _actor(access, info), bank_account, lines, skip_duplicates=True
    )
    access.session.commit()
    return result


@router.delete("/statement-lines/{line_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_statement_line(line_id: int, access: ClerkAccess) -> None:
    """Deletes a line that is not matched and not part of a finished reconciliation."""
    line = statements.get_line(access.session, line_id, lock=True)
    statements.delete_line(access.session, line)
    access.session.commit()


@router.get("/statement-lines/{line_id}/candidates", response_model=list[LedgerItemOut])
def list_candidates(line_id: int, access: TenantAccessDep) -> list[LedgerItemOut]:
    """Ledger entries this statement line could be: same account and amount, not matched."""
    return statements.candidates(access.session, statements.get_line(access.session, line_id))


def _line_out(access: TenantAccess, line_id: int) -> StatementLineOut:
    line = statements.get_line(access.session, line_id)
    return statements.to_lines_out(access.session, [line])[0]


@router.post("/statement-lines/{line_id}/match", response_model=StatementLineOut)
def match_statement_line(
    line_id: int, body: MatchIn, access: ClerkAccess, info: RequestInfoDep
) -> StatementLineOut:
    line = statements.get_line(access.session, line_id, lock=True)
    statements.match(access.session, _actor(access, info), line, body.journal_line_id)
    access.session.commit()
    return _line_out(access, line_id)


@router.post("/statement-lines/{line_id}/unmatch", response_model=StatementLineOut)
def unmatch_statement_line(
    line_id: int, access: ClerkAccess, info: RequestInfoDep
) -> StatementLineOut:
    line = statements.get_line(access.session, line_id, lock=True)
    statements.unmatch(access.session, _actor(access, info), line)
    access.session.commit()
    return _line_out(access, line_id)


@router.post("/statement-lines/{line_id}/create-entry", response_model=StatementLineOut)
def create_entry_from_line(
    line_id: int, body: CreateEntryIn, access: AccountantAccess, info: RequestInfoDep
) -> StatementLineOut:
    """Posts a journal entry for a line that is not in the books yet, and matches it."""
    line = statements.get_line(access.session, line_id, lock=True)
    statements.create_entry(
        access.session, _actor(access, info), line, body.account_id, body.description
    )
    access.session.commit()
    return _line_out(access, line_id)


# --- Reconciliation ------------------------------------------------------------------


@router.get(
    "/accounts/{bank_account_id}/reconciliation-report", response_model=ReconciliationReportOut
)
def get_reconciliation_report(
    bank_account_id: int, access: TenantAccessDep, as_of: date | None = None
) -> ReconciliationReportOut:
    """The statement and ledger balances on `as_of` (today if left out), and what differs."""
    bank_account = accounts.get_bank_account(access.session, bank_account_id)
    return reconciliation.report(access.session, bank_account, as_of or utcnow().date())


@router.get("/accounts/{bank_account_id}/reconciliations", response_model=list[ReconciliationOut])
def list_reconciliations(bank_account_id: int, access: TenantAccessDep) -> list[ReconciliationOut]:
    accounts.get_bank_account(access.session, bank_account_id)
    return [
        reconciliation.to_reconciliation_out(r)
        for r in reconciliation.list_reconciliations(access.session, bank_account_id)
    ]


@router.post(
    "/accounts/{bank_account_id}/reconciliations",
    response_model=ReconciliationOut,
    status_code=status.HTTP_201_CREATED,
)
def finish_reconciliation(
    bank_account_id: int, body: ReconciliationIn, access: AccountantAccess, info: RequestInfoDep
) -> ReconciliationOut:
    """Finishes a reconciliation, which locks the statement lines up to its date."""
    bank_account = accounts.get_bank_account(access.session, bank_account_id, lock=True)
    finished = reconciliation.finish(access.session, _actor(access, info), bank_account, body)
    access.session.commit()
    return reconciliation.to_reconciliation_out(finished)


@router.delete(
    "/accounts/{bank_account_id}/reconciliations/latest", status_code=status.HTTP_204_NO_CONTENT
)
def undo_latest_reconciliation(
    bank_account_id: int, access: AdminAccess, info: RequestInfoDep
) -> None:
    """Removes the latest reconciliation, so its statement lines can be changed again."""
    bank_account = accounts.get_bank_account(access.session, bank_account_id, lock=True)
    reconciliation.undo_latest(access.session, _actor(access, info), bank_account)
    access.session.commit()
