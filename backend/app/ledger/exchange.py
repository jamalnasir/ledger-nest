"""Documents in a foreign currency: converting them, and exchange gains and losses.

An invoice, bill or payment may be in another currency than the company's books. Its
own amounts stay in that currency. The ledger holds both: each line keeps the foreign
amount and what it was worth in the company's currency at the document's rate.

A document is settled in its own currency, but what it was booked at and what settles
it were converted at different rates. The difference is an exchange gain or loss, and
is posted when the two are put against each other.
"""

from datetime import date
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ledger import journals
from app.ledger.common import Actor
from app.ledger.documents import round_money
from app.ledger.models import Account, AccountType, JournalEntry, JournalLine
from app.tenancy.companies import company_currency

ZERO = Decimal(0)
# The account exchange differences go to. It is added to the chart when first needed.
EXCHANGE_CODE = "6950"
EXCHANGE_NAME = "Exchange gains and losses"


def document_currency(
    session: Session, currency: str | None, rate: Decimal | None
) -> tuple[str | None, Decimal | None]:
    """The foreign currency and rate of a document, or (None, None) for the company's own."""
    base = company_currency(session)
    if currency is None or currency == base:
        return None, None
    if rate is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"Enter the exchange rate: what 1 {currency} is worth in {base}",
        )
    return currency, rate


def to_base(amount: Decimal, rate: Decimal | None, places: int) -> Decimal:
    """`amount` in the company's currency. With no rate it already is."""
    return amount if rate is None else round_money(amount * rate, places)


def share(
    amount: Decimal, open_foreign: Decimal, open_base: Decimal, rate: Decimal | None, places: int
) -> Decimal:
    """What `amount` of a balance is in the company's currency.

    The part that uses up the balance takes all that is left of it, so a document that
    is fully settled leaves nothing behind in the ledger through rounding.
    """
    if rate is None:
        return amount
    if amount >= open_foreign:
        return open_base
    return min(round_money(amount * rate, places), open_base)


def convert_entry(
    entry: JournalEntry,
    control: JournalLine,
    currency: str,
    rate: Decimal,
    places: int,
    base_only: int = 0,
) -> Decimal:
    """Turns the entry of a foreign document into one the ledger can hold.

    Every line was built with the document's own amounts. They are kept as the foreign
    amounts and converted one by one; the control line (receivables or payables) takes
    whatever makes the entry balance, and that amount is returned. The last `base_only`
    lines are already in the company's currency, such as the cost of stock sold.
    """
    converted = entry.lines[: len(entry.lines) - base_only] if base_only else entry.lines
    gap = ZERO
    for line in entry.lines:
        # A line that has not been saved yet has no amount on the side it does not use.
        line.debit, line.credit = line.debit or ZERO, line.credit or ZERO
        if line is control:
            continue
        if any(line is candidate for candidate in converted):
            line.foreign_debit, line.foreign_credit = line.debit, line.credit
            line.debit = round_money(line.debit * rate, places)
            line.credit = round_money(line.credit * rate, places)
        gap += line.credit - line.debit
    control.foreign_debit, control.foreign_credit = control.debit, control.credit
    if (gap > 0) != (control.debit > 0) or gap == 0:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "At this exchange rate the document is worth nothing. Check the rate.",
        )
    control.debit, control.credit = (gap, ZERO) if gap > 0 else (ZERO, -gap)
    entry.currency, entry.exchange_rate = currency, rate
    return abs(gap)


def exchange_account(session: Session) -> Account:
    """The account for exchange gains and losses, made the first time it is needed."""
    account = session.scalar(select(Account).where(Account.code == EXCHANGE_CODE))
    if account is None:
        account = Account(code=EXCHANGE_CODE, name=EXCHANGE_NAME, type=AccountType.EXPENSE)
        session.add(account)
        session.flush()
    return account


def post_difference(
    session: Session,
    actor: Actor,
    *,
    on: date,
    control_account_id: int,
    control_debit: Decimal,
    description: str,
    source_type: str,
    source_id: int,
) -> None:
    """Posts an exchange difference between a control account and the exchange account.

    `control_debit` is what to debit receivables or payables with; negative credits it.
    The other side is the gain (a credit) or the loss (a debit). Nothing is posted for
    a difference of zero.
    """
    if not control_debit:
        return
    amount = abs(control_debit)
    first, second = ("debit", "credit") if control_debit > 0 else ("credit", "debit")
    entry = JournalEntry(
        entry_date=on,
        description=description[:500],
        source_type=source_type,
        source_id=source_id,
        created_by_id=actor.user_id,
        lines=[
            JournalLine(line_no=1, account_id=control_account_id, **{first: amount}),
            JournalLine(line_no=2, account_id=exchange_account(session).id, **{second: amount}),
        ],
    )
    session.add(entry)
    session.flush()
    journals.post_entry(session, actor, entry)
