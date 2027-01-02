"""Working out tax on a line, and where it is posted. Shared by invoices, bills and orders.

Nothing here knows about a country: a rate has a percentage, a kind, accounts, a
recoverable share and perhaps components. Countries differ only in the rates they use.
"""

from collections.abc import Iterable
from dataclasses import dataclass
from decimal import Decimal
from typing import Protocol

from app.ledger.documents import round_money
from app.sales.models import TaxKind, TaxRate

ZERO = Decimal(0)
HUNDRED = Decimal(100)


@dataclass(frozen=True)
class LineTax:
    # The line without tax.
    amount: Decimal
    # Tax charged on the document, and so part of its total.
    tax_amount: Decimal
    # Tax the buyer accounts for itself (a reverse-charge line on a bill). Not in the total.
    reverse_tax_amount: Decimal
    percent: Decimal


def line_tax(
    rate: TaxRate | None, value: Decimal, places: int, *, inclusive: bool, purchase: bool
) -> LineTax:
    """Tax on a line whose quantity times unit price is `value`.

    `inclusive` says the price already contains the tax, so the tax is taken out of it
    rather than added to it.
    """
    value = round_money(value, places)
    if rate is None or not rate.rate:
        return LineTax(value, ZERO, ZERO, ZERO)
    if rate.kind is TaxKind.REVERSE_CHARGE:
        # The seller charges nothing, so the price is the amount without tax either way.
        reverse = round_money(value * rate.rate / HUNDRED, places) if purchase else ZERO
        return LineTax(value, ZERO, reverse, rate.rate)
    if inclusive:
        tax = round_money(value * rate.rate / (HUNDRED + rate.rate), places)
        return LineTax(value - tax, tax, ZERO, rate.rate)
    return LineTax(value, round_money(value * rate.rate / HUNDRED, places), ZERO, rate.rate)


def parts(rate: TaxRate) -> list[TaxRate]:
    """The single taxes a rate stands for: its components, or itself."""
    return [link.component for link in rate.components] or [rate]


def split(rate: TaxRate, tax: Decimal, places: int) -> list[tuple[TaxRate, Decimal]]:
    """Shares `tax` among the parts of a group by their percentages.

    The last part takes what rounding leaves, so the shares always add up to `tax`.
    """
    members = parts(rate)
    total_rate = sum((member.rate for member in members), ZERO)
    shares: list[tuple[TaxRate, Decimal]] = []
    left = tax
    for member in members[:-1]:
        share = round_money(tax * member.rate / total_rate, places) if total_rate else ZERO
        shares.append((member, share))
        left -= share
    shares.append((members[-1], left))
    return shares


def recoverable(rate: TaxRate, tax: Decimal, places: int) -> Decimal:
    """The part of tax paid on a purchase that can be claimed back."""
    return round_money(tax * rate.recoverable_percent / HUNDRED, places)


def purchase_account(rate: TaxRate) -> int:
    return rate.purchase_account_id or rate.account_id


class PurchaseLine(Protocol):
    """What a bill line and an expense line share."""

    account_id: int
    description: str
    tax_rate_id: int | None
    amount: Decimal
    tax_amount: Decimal
    reverse_tax_amount: Decimal


def purchase_postings(
    lines: Iterable[PurchaseLine], rates: dict[int, TaxRate], places: int
) -> list[tuple[int, str | None, Decimal]]:
    """What a purchase posts besides its total: (account, description, amount) rows.

    Tax that can be claimed back goes to the tax's account. The rest is a cost, and is
    added to the line's own expense or asset. On a reverse-charge line the tax is also
    owed: the same amount comes back negative, for the account of tax collected, and is
    posted on the other side from the lines.
    """
    amounts: list[tuple[int, str | None, Decimal]] = []
    tax_by_account: dict[int, Decimal] = {}
    owed_by_account: dict[int, Decimal] = {}
    for line in lines:
        cost = line.amount
        tax = line.tax_amount + line.reverse_tax_amount
        if tax and line.tax_rate_id is not None:
            for part, share in split(rates[line.tax_rate_id], tax, places):
                claimed = recoverable(part, share, places)
                cost += share - claimed
                if claimed:
                    account_id = purchase_account(part)
                    tax_by_account[account_id] = tax_by_account.get(account_id, ZERO) + claimed
                if line.reverse_tax_amount:
                    owed_by_account[part.account_id] = (
                        owed_by_account.get(part.account_id, ZERO) + share
                    )
        if cost:
            amounts.append((line.account_id, line.description, cost))
    amounts += [(account_id, "Tax", amount) for account_id, amount in tax_by_account.items()]
    amounts += [
        (account_id, "Tax owed on a reverse charge", -amount)
        for account_id, amount in owed_by_account.items()
    ]
    return amounts
