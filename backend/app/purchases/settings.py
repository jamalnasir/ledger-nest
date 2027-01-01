"""The account that holds what is owed to vendors."""

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ledger.accounts import has_children
from app.ledger.common import Actor, audit
from app.ledger.models import Account, AccountType
from app.purchases.models import PurchaseSettings

# The payables account of the default chart, used until another one is chosen.
DEFAULT_PAYABLE_CODE = "2000"


def find_payable_account(session: Session) -> Account | None:
    settings = session.scalar(select(PurchaseSettings))
    if settings is not None:
        return session.scalar(select(Account).where(Account.id == settings.payable_account_id))
    return session.scalar(
        select(Account).where(
            Account.code == DEFAULT_PAYABLE_CODE, Account.type == AccountType.LIABILITY
        )
    )


def payable_account(session: Session) -> Account:
    account = find_payable_account(session)
    if account is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Choose the accounts payable account in the purchases settings first",
        )
    return account


def set_payable_account(session: Session, actor: Actor, account_id: int) -> Account:
    account = session.scalar(select(Account).where(Account.id == account_id))
    if account is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Account not found")
    if account.type is not AccountType.LIABILITY:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "The accounts payable account must be a liability account",
        )
    if not account.is_active or has_children(session, account.id):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Choose an active account with no accounts under it",
        )
    settings = session.scalar(select(PurchaseSettings).with_for_update())
    previous = None if settings is None else settings.payable_account_id
    if settings is None:
        settings = PurchaseSettings(payable_account_id=account.id)
        session.add(settings)
    else:
        settings.payable_account_id = account.id
    session.flush()
    if previous != account.id:
        audit(
            session,
            actor,
            "purchase_settings.updated",
            "purchase_settings",
            settings.id,
            {"payable_account_id": {"from": previous, "to": account.id}},
        )
    return account
