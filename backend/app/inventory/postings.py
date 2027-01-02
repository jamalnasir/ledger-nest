"""What invoices and bills do to stock when they are posted.

Each function moves the stock and returns the extra lines for the document's journal
entry, so the movement and its posting are made in the same transaction.
"""

from dataclasses import dataclass
from decimal import Decimal
from typing import TYPE_CHECKING

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.inventory import stock
from app.items.models import Item
from app.ledger.documents import round_money
from app.ledger.models import Account, AccountType
from app.tax.calc import recoverable, split

if TYPE_CHECKING:
    from app.purchases.models import Bill, BillLine
    from app.sales.models import Invoice, TaxRate

ZERO = Decimal(0)


@dataclass(frozen=True)
class Posting:
    account_id: int
    description: str
    debit: Decimal = ZERO
    credit: Decimal = ZERO


class _Totals:
    """Adds up debits and credits by account, so an entry gets one line for each."""

    def __init__(self) -> None:
        self._amounts: dict[tuple[int, str, bool], Decimal] = {}

    def add(self, account_id: int, description: str, *, debit: Decimal) -> None:
        """A positive `debit` is a debit, a negative one a credit."""
        if not debit:
            return
        key = (account_id, description, debit > 0)
        self._amounts[key] = self._amounts.get(key, ZERO) + abs(debit)

    def postings(self) -> list[Posting]:
        return [
            Posting(account_id, description, **{("debit" if is_debit else "credit"): amount})
            for (account_id, description, is_debit), amount in self._amounts.items()
        ]


def _cost_accounts(session: Session, items: dict[int, Item], fallback: Account) -> dict[int, int]:
    """The cost of sales account of each item: its own expense account, or the company's."""
    wanted = {item.expense_account_id for item in items.values()} - {None}
    expense_ids = set(
        session.scalars(
            select(Account.id).where(Account.id.in_(wanted), Account.type == AccountType.EXPENSE)
        )
    )
    return {
        item.id: (
            item.expense_account_id
            if item.expense_account_id is not None and item.expense_account_id in expense_ids
            else fallback.id
        )
        for item in items.values()
    }


def purchase_cost(line: "BillLine", rates: dict[int, "TaxRate"], places: int) -> Decimal:
    """What a bill line costs: its amount and the tax on it that cannot be claimed back."""
    cost = line.amount
    tax = line.tax_amount + line.reverse_tax_amount
    if tax and line.tax_rate_id is not None:
        for part, share in split(rates[line.tax_rate_id], tax, places):
            cost += share - recoverable(part, share, places)
    return cost


def post_sale(session: Session, invoice: "Invoice", label: str, places: int) -> list[Posting]:
    """Takes what an invoice sells out of stock, or puts back what a credit note returns.

    The cost goes from inventory to cost of goods sold, or back. Goods that come back
    are valued at what the item costs now, since nothing says which sale they were from.
    """
    tracked = stock.tracked_item_ids(session, (line.item_id for line in invoice.lines))
    lines = [line for line in invoice.lines if line.item_id in tracked]
    if not lines:
        return []
    books = stock.accounts(session)
    items = stock.lock_items(session, tracked)
    cost_accounts = _cost_accounts(session, items, books.cogs)
    returned = invoice.kind.value == "credit_note"
    totals = _Totals()
    for line in lines:
        if line.item_id is None:
            continue
        item = items[line.item_id]
        if line.warehouse_id is None:
            line.warehouse_id = stock.default_warehouse(session).id
        if returned:
            worth = round_money(
                stock.unit_cost(session, item, line.warehouse_id) * line.quantity, places
            )
            stock.receive(
                session,
                item,
                line.warehouse_id,
                invoice.invoice_date,
                line.quantity,
                worth,
                source_type="invoice",
                source_id=invoice.id,
                description=f"Credit note {label}",
            )
            cost = -worth
        else:
            movement = stock.issue(
                session,
                item,
                line.warehouse_id,
                invoice.invoice_date,
                line.quantity,
                source_type="invoice",
                source_id=invoice.id,
                description=f"Invoice {label}",
            )
            cost = -movement.value
        totals.add(cost_accounts[item.id], "Cost of goods sold", debit=cost)
        totals.add(books.inventory.id, "Inventory", debit=-cost)
    return totals.postings()


def prepare_purchase(session: Session, bill: "Bill") -> list["BillLine"]:
    """Points the lines that buy stock at the inventory account, and gives each its
    warehouse. Returns those lines. Call before working out what the bill posts.
    """
    tracked = stock.tracked_item_ids(session, (line.item_id for line in bill.lines))
    lines = [line for line in bill.lines if line.item_id in tracked]
    if lines:
        inventory = stock.accounts(session).inventory
        for line in lines:
            line.account_id = inventory.id
            if line.warehouse_id is None:
                line.warehouse_id = stock.default_warehouse(session).id
    return lines


def post_purchase(
    session: Session,
    bill: "Bill",
    lines: list["BillLine"],
    rates: dict[int, "TaxRate"],
    label: str,
    places: int,
    base_places: int | None = None,
) -> list[Posting]:
    """Puts what a bill buys into stock, or takes out what a vendor credit sends back.

    A bill's own lines already debit inventory with what was paid, so nothing more is
    posted. A vendor credit credits inventory with what the vendor gives back, but the
    stock leaves at what it cost; the difference goes to cost of goods sold.
    """
    if not lines:
        return []
    books = stock.accounts(session)
    items = stock.lock_items(session, (line.item_id for line in lines if line.item_id))
    cost_accounts = _cost_accounts(session, items, books.cogs)
    returned = bill.kind.value == "vendor_credit"
    totals = _Totals()
    for line in lines:
        if line.item_id is None or line.warehouse_id is None:
            continue
        item = items[line.item_id]
        worth = purchase_cost(line, rates, places)
        if bill.exchange_rate is not None:
            # Stock is valued in the company's currency, at the bill's rate.
            worth = round_money(worth * bill.exchange_rate, base_places or places)
        if not returned:
            stock.receive(
                session,
                item,
                line.warehouse_id,
                bill.bill_date,
                line.quantity,
                worth,
                source_type="bill",
                source_id=bill.id,
                description=f"Bill {label}",
            )
            continue
        movement = stock.issue(
            session,
            item,
            line.warehouse_id,
            bill.bill_date,
            line.quantity,
            source_type="bill",
            source_id=bill.id,
            description=f"Vendor credit {label}",
        )
        difference = worth + movement.value  # credited by the vendor, less what it cost
        totals.add(books.inventory.id, "Cost difference on a return", debit=difference)
        totals.add(cost_accounts[item.id], "Cost difference on a return", debit=-difference)
    return totals.postings()
