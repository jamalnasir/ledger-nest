"""What a new organisation gets: the default chart of accounts and its first financial year."""

from datetime import date

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.db import utcnow
from app.ledger.accounts import create_default_accounts
from app.ledger.common import Actor
from app.ledger.models import Account, FiscalYear
from app.ledger.periods import create_fiscal_year
from app.tenancy.context import tenant_context


def set_up_ledger(session: Session, actor: Actor) -> None:
    """Gives the actor's company whatever it is missing. Safe to run again. Does not commit."""
    with tenant_context(actor.tenant_id, actor.company_id):
        if not session.scalar(select(func.count(Account.id))):
            create_default_accounts(session)
        if not session.scalar(select(func.count(FiscalYear.id))):
            # Part of creating the organisation, which has its own audit entry.
            create_fiscal_year(session, actor, date(utcnow().year, 1, 1), audited=False)
