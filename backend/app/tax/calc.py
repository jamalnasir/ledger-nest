"""Working out tax on a line, and where it is posted. Shared by invoices, bills and orders.

Nothing here knows about a country: a rate has a percentage, a kind, accounts, a
recoverable share and perhaps components. Countries differ only in the rates they use.
"""

from dataclasses import dataclass
from decimal import Decimal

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
