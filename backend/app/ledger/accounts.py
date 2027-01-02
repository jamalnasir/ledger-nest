"""The chart of accounts."""

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ledger.common import Actor, audit
from app.ledger.defaults import DEFAULT_ACCOUNTS, DEFAULT_CASH_FLOW
from app.ledger.models import Account, JournalLine
from app.ledger.schemas import AccountCreateIn, AccountOut, AccountUpdateIn


def to_account_out(account: Account) -> AccountOut:
    return AccountOut(
        id=account.id,
        code=account.code,
        name=account.name,
        type=account.type,
        parent_id=account.parent_id,
        is_active=account.is_active,
        cash_flow=account.cash_flow,
        is_intercompany=account.is_intercompany,
    )


def list_accounts(session: Session) -> list[Account]:
    return list(session.scalars(select(Account).order_by(Account.code)))


def get_account(session: Session, account_id: int, *, lock: bool = False) -> Account:
    statement = select(Account).where(Account.id == account_id)
    if lock:
        statement = statement.with_for_update()
    account = session.scalar(statement)
    if account is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Account not found")
    return account


def create_default_accounts(session: Session) -> int:
    """Adds the default chart. Only for an organisation that has no accounts yet."""
    if session.scalar(select(func.count(Account.id))):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "This organisation already has a chart of accounts"
        )
    session.add_all(
        Account(code=code, name=name, type=type_, cash_flow=DEFAULT_CASH_FLOW.get(code))
        for code, name, type_ in DEFAULT_ACCOUNTS
    )
    session.flush()
    return len(DEFAULT_ACCOUNTS)


def has_lines(session: Session, account_id: int) -> bool:
    found = session.scalar(
        select(JournalLine.id).where(JournalLine.account_id == account_id).limit(1)
    )
    return found is not None


def has_children(session: Session, account_id: int) -> bool:
    found = session.scalar(select(Account.id).where(Account.parent_id == account_id).limit(1))
    return found is not None


def _check_code_is_free(session: Session, code: str, *, except_id: int | None = None) -> None:
    existing = session.scalar(select(Account.id).where(Account.code == code))
    if existing is not None and existing != except_id:
        raise HTTPException(status.HTTP_409_CONFLICT, f"Account code {code} is already in use")


def _check_parent(session: Session, account: Account, parent_id: int) -> None:
    """A parent must be of the same type, hold no entries itself, and not sit below `account`."""
    parent = session.scalar(select(Account).where(Account.id == parent_id))
    if parent is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Parent account not found")
    if parent.type is not account.type:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"The parent must be of the same type ({account.type.value})",
        )
    if has_lines(session, parent.id):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"{parent.code} {parent.name} has journal entries, so it cannot be a parent account",
        )
    ancestor: Account | None = parent
    while ancestor is not None:
        if ancestor.id == account.id:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "An account cannot be placed under itself",
            )
        ancestor = (
            None
            if ancestor.parent_id is None
            else session.scalar(select(Account).where(Account.id == ancestor.parent_id))
        )


def create_account(session: Session, actor: Actor, body: AccountCreateIn) -> Account:
    _check_code_is_free(session, body.code)
    account = Account(
        code=body.code,
        name=body.name,
        type=body.type,
        cash_flow=body.cash_flow,
        is_intercompany=body.is_intercompany,
    )
    if body.parent_id is not None:
        _check_parent(session, account, body.parent_id)
        account.parent_id = body.parent_id
    session.add(account)
    session.flush()
    audit(
        session,
        actor,
        "account.created",
        "account",
        account.id,
        {"code": account.code, "name": account.name, "type": account.type.value},
    )
    return account


def update_account(
    session: Session, actor: Actor, account: Account, body: AccountUpdateIn
) -> Account:
    """Changes code, name, parent or active state. The type of an account never changes."""
    changes: dict[str, object] = {}
    if body.code != account.code:
        _check_code_is_free(session, body.code, except_id=account.id)
        changes["code"] = {"from": account.code, "to": body.code}
        account.code = body.code
    if body.name != account.name:
        changes["name"] = {"from": account.name, "to": body.name}
        account.name = body.name
    if body.parent_id != account.parent_id:
        if body.parent_id is not None:
            _check_parent(session, account, body.parent_id)
        changes["parent_id"] = {"from": account.parent_id, "to": body.parent_id}
        account.parent_id = body.parent_id
    if body.is_active != account.is_active:
        changes["is_active"] = {"from": account.is_active, "to": body.is_active}
        account.is_active = body.is_active
    if body.cash_flow != account.cash_flow:
        changes["cash_flow"] = {"from": account.cash_flow, "to": body.cash_flow}
        account.cash_flow = body.cash_flow
    if body.is_intercompany != account.is_intercompany:
        changes["is_intercompany"] = {"from": account.is_intercompany, "to": body.is_intercompany}
        account.is_intercompany = body.is_intercompany
    if changes:
        audit(session, actor, "account.updated", "account", account.id, changes)
    return account


def delete_account(session: Session, actor: Actor, account: Account) -> None:
    """Only an account that was never used can be deleted; others can be made inactive."""
    if has_lines(session, account.id):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This account has journal entries. Make it inactive instead of deleting it.",
        )
    if has_children(session, account.id):
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Move or delete the accounts under this one first"
        )
    audit(
        session,
        actor,
        "account.deleted",
        "account",
        account.id,
        {"code": account.code, "name": account.name, "type": account.type.value},
    )
    session.delete(account)
