"""Tax rates, and the account that holds what customers owe."""

from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ledger.accounts import has_children
from app.ledger.common import Actor, audit
from app.ledger.models import Account, AccountType
from app.purchases.models import BillLine
from app.sales.models import InvoiceLine, SalesSettings, TaxKind, TaxRate, TaxRateComponent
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


def _in_use(session: Session, rate_ids: set[int]) -> set[int]:
    """The rates among `rate_ids` that an invoice, a bill or a group already uses."""
    if not rate_ids:
        return set()
    used: set[int] = set()
    for column in (InvoiceLine.tax_rate_id, BillLine.tax_rate_id, TaxRateComponent.component_id):
        used |= set(session.scalars(select(column).where(column.in_(rate_ids)).distinct()))
    return used


def to_tax_rate_out(rate: TaxRate, in_use: bool = False) -> TaxRateOut:
    return TaxRateOut(
        id=rate.id,
        name=rate.name,
        rate=rate.rate,
        kind=rate.kind,
        account_id=rate.account_id,
        purchase_account_id=rate.purchase_account_id,
        recoverable_percent=rate.recoverable_percent,
        component_ids=[link.component_id for link in rate.components],
        in_use=in_use,
        is_active=rate.is_active,
    )


def tax_rates_out(session: Session, rates: list[TaxRate]) -> list[TaxRateOut]:
    used = _in_use(session, {rate.id for rate in rates})
    return [to_tax_rate_out(rate, rate.id in used) for rate in rates]


def list_tax_rates(session: Session) -> list[TaxRate]:
    return list(session.scalars(select(TaxRate).order_by(TaxRate.name)).unique())


def get_tax_rate(session: Session, rate_id: int, *, lock: bool = False) -> TaxRate:
    statement = select(TaxRate).where(TaxRate.id == rate_id)
    if lock:
        statement = statement.with_for_update()
    rate = session.scalars(statement).unique().one_or_none()
    if rate is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Tax rate not found")
    return rate


def _check(session: Session, body: TaxRateIn, *, except_id: int | None = None) -> list[TaxRate]:
    """Checks a rate before it is saved, and returns its components in the order given."""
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
    if body.purchase_account_id is not None:
        purchase = session.scalar(select(Account).where(Account.id == body.purchase_account_id))
        if purchase is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Account not found")
        if purchase.type not in (AccountType.ASSET, AccountType.LIABILITY):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "Tax paid on purchases goes to an asset or a liability account",
            )
    if not body.component_ids:
        return []
    found = {
        rate.id: rate
        for rate in session.scalars(
            select(TaxRate).where(TaxRate.id.in_(body.component_ids))
        ).unique()
    }
    components = []
    for component_id in body.component_ids:
        component = found.get(component_id)
        if component is None or component.id == except_id:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Unknown component")
        if component.components or component.kind is not TaxKind.STANDARD:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"{component.name} cannot be part of a group: only single standard rates can",
            )
        components.append(component)
    if sum((component.rate for component in components), Decimal(0)) > 100:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "The components add up to more than 100%"
        )
    return components


def _set(rate: TaxRate, body: TaxRateIn, components: list[TaxRate]) -> None:
    rate.name = body.name
    rate.kind = body.kind
    rate.rate = (
        sum((component.rate for component in components), Decimal(0)) if components else body.rate
    )
    rate.account_id = body.account_id
    rate.purchase_account_id = body.purchase_account_id
    rate.recoverable_percent = body.recoverable_percent
    rate.is_active = body.is_active
    if [link.component_id for link in rate.components] != [c.id for c in components]:
        rate.components = [
            TaxRateComponent(component_id=component.id, position=position)
            for position, component in enumerate(components)
        ]


def _facts(rate: TaxRate) -> dict[str, object]:
    return {
        "name": rate.name,
        "rate": f"{rate.rate:.4f}",
        "kind": rate.kind.value,
        "recoverable_percent": f"{rate.recoverable_percent:.4f}",
        "components": [link.component_id for link in rate.components],
        "is_active": rate.is_active,
    }


def create_tax_rate(session: Session, actor: Actor, body: TaxRateIn) -> TaxRate:
    components = _check(session, body)
    rate = TaxRate()
    _set(rate, body, components)
    session.add(rate)
    session.flush()
    audit(session, actor, "tax_rate.created", "tax_rate", rate.id, _facts(rate))
    return rate


def update_tax_rate(session: Session, actor: Actor, rate: TaxRate, body: TaxRateIn) -> TaxRate:
    """Changes a rate. Once it is used, what it means is fixed: its percentage, kind,
    recoverable share and components. A changed tax is a new rate, and the old one is
    made inactive, so that documents and reports of earlier periods stay as they were.
    """
    components = _check(session, body, except_id=rate.id)
    before = _facts(rate)
    was_group = bool(rate.components)
    _set(rate, body, components)
    session.flush()
    after = _facts(rate)
    fixed = ("rate", "kind", "recoverable_percent", "components")
    if any(before[field] != after[field] for field in fixed) and _in_use(session, {rate.id}):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This tax rate is already used, so its percentage, kind, recoverable share and "
            "components are fixed. Make it inactive and add a new rate instead.",
        )
    if components and not was_group and _in_use(session, {rate.id}):
        raise HTTPException(status.HTTP_409_CONFLICT, "A rate that is used cannot become a group")
    changes = {
        field: {"from": before[field], "to": after[field]}
        for field in before
        if before[field] != after[field]
    }
    audit(session, actor, "tax_rate.updated", "tax_rate", rate.id, changes or None)
    return rate


def delete_tax_rate(session: Session, actor: Actor, rate: TaxRate) -> None:
    if _in_use(session, {rate.id}):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This tax rate is used on invoices or bills, or in a group. "
            "Make it inactive instead of deleting it.",
        )
    audit(session, actor, "tax_rate.deleted", "tax_rate", rate.id, {"name": rate.name})
    session.delete(rate)
