"""Rules on who may post: a posting limit from the member's role, and a second person."""

from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy.orm import Session

from app.ledger.common import Actor
from app.tenancy.companies import active_company


def check_post_limit(session: Session, actor: Actor, amount: Decimal) -> None:
    """Refuses a posting larger than the limit of the member's role."""
    if actor.post_limit is not None and amount > actor.post_limit:
        currency = active_company(session).base_currency
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            f"This is above your posting limit of {currency} {actor.post_limit:,.2f}. "
            "Ask someone with a higher limit to post it.",
        )


def check_second_person(
    session: Session, actor: Actor, prepared_by_id: int | None, noun: str
) -> None:
    """In a company that asks for it, whoever prepared a record cannot post it too."""
    if actor.user_id is None or prepared_by_id != actor.user_id:
        return
    if active_company(session).require_second_person:
        raise HTTPException(
            status.HTTP_403_FORBIDDEN,
            f"You prepared this {noun}, so someone else has to post it. "
            "This company asks for a second person on every posting.",
        )
