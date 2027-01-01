"""Tax rates, and the account that holds what customers owe."""

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ledger.accounts import has_children
from app.ledger.common import Actor, audit
from app.ledger.models import Account, AccountType
from app.purchases.models import BillLine
from app.sales.models import InvoiceLine, SalesSettings, TaxRate
from app.sales.schemas import TaxRateIn, TaxRateOut

# The receivables account of the default chart, used until another one is chosen.
DEFAULT_RECEIVABLE_CODE = "1100"


# --- Receivables account -------------------------------------------------------------


def find_receivable_account(session: Session) -> Account | None:
    settings = session.scalar(select(SalesSettings))
    if settings is not None:
        return session.scalar(select(Account).where(Account.id == settings.receivable_account_id))
    return session.scalar(
        select(Account).where(
            Account.code == DEFAULT_RECEIVABLE_CODE, Account.type == AccountType.ASSET
        )
    )


def receivable_account(session: Session) -> Account:
    account = find_receivable_account(session)
    if account is None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Choose the accounts receivable account in the sales settings first",
        )
    return account


def set_receivable_account(session: Session, actor: Actor, account_id: int) -> Account:
    account = session.scalar(select(Account).where(Account.id == account_id))
    if account is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Account not found")
    if account.type is not AccountType.ASSET:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "The accounts receivable account must be an asset account",
        )
    if not account.is_active or has_children(session, account.id):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Choose an active account with no accounts under it",
        )
    settings = session.scalar(select(SalesSettings).with_for_update())
    previous = None if settings is None else settings.receivable_account_id
    if settings is None:
        settings = SalesSettings(receivable_account_id=account.id)
        session.add(settings)
    else:
        settings.receivable_account_id = account.id
    session.flush()
    if previous != account.id:
        audit(
            session,
            actor,
            "sales_settings.updated",
            "sales_settings",
            settings.id,
            {"receivable_account_id": {"from": previous, "to": account.id}},
        )
    return account


# --- Tax rates -----------------------------------------------------------------------


def to_tax_rate_out(rate: TaxRate) -> TaxRateOut:
    return TaxRateOut(
        id=rate.id,
        name=rate.name,
        rate=rate.rate,
        account_id=rate.account_id,
        is_active=rate.is_active,
    )


def list_tax_rates(session: Session) -> list[TaxRate]:
    return list(session.scalars(select(TaxRate).order_by(TaxRate.name)))


def get_tax_rate(session: Session, rate_id: int, *, lock: bool = False) -> TaxRate:
    statement = select(TaxRate).where(TaxRate.id == rate_id)
    if lock:
        statement = statement.with_for_update()
    rate = session.scalar(statement)
    if rate is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Tax rate not found")
    return rate


def _check(session: Session, body: TaxRateIn, *, except_id: int | None = None) -> None:
    existing = session.scalar(select(TaxRate.id).where(TaxRate.name == body.name))
    if existing is not None and existing != except_id:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"There is already a tax rate named {body.name}"
        )
    account = session.scalar(select(Account).where(Account.id == body.account_id))
    if account is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Account not found")
    if account.type is not AccountType.LIABILITY:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Tax collected is owed to the tax office, so its account must be a liability",
        )


def create_tax_rate(session: Session, actor: Actor, body: TaxRateIn) -> TaxRate:
    _check(session, body)
    rate = TaxRate(
        name=body.name, rate=body.rate, account_id=body.account_id, is_active=body.is_active
    )
    session.add(rate)
    session.flush()
    audit(
        session,
        actor,
        "tax_rate.created",
        "tax_rate",
        rate.id,
        {"name": rate.name, "rate": f"{rate.rate:.4f}"},
    )
    return rate


def update_tax_rate(session: Session, actor: Actor, rate: TaxRate, body: TaxRateIn) -> TaxRate:
    """Changes a rate. Invoices keep the percentage they were saved with."""
    _check(session, body, except_id=rate.id)
    before = {"name": rate.name, "rate": f"{rate.rate:.4f}", "is_active": rate.is_active}
    rate.name = body.name
    rate.rate = body.rate
    rate.account_id = body.account_id
    rate.is_active = body.is_active
    after = {"name": rate.name, "rate": f"{rate.rate:.4f}", "is_active": rate.is_active}
    changes = {
        field: {"from": before[field], "to": after[field]}
        for field in before
        if before[field] != after[field]
    }
    audit(session, actor, "tax_rate.updated", "tax_rate", rate.id, changes or None)
    return rate


def delete_tax_rate(session: Session, actor: Actor, rate: TaxRate) -> None:
    on_invoice = select(InvoiceLine.id).where(InvoiceLine.tax_rate_id == rate.id).limit(1)
    on_bill = select(BillLine.id).where(BillLine.tax_rate_id == rate.id).limit(1)
    if session.scalar(on_invoice) is not None or session.scalar(on_bill) is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This tax rate is used on invoices or bills. Make it inactive instead of deleting it.",
        )
    audit(session, actor, "tax_rate.deleted", "tax_rate", rate.id, {"name": rate.name})
    session.delete(rate)
