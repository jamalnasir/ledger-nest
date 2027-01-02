"""What is open in foreign currencies, and revaluing it."""

from dataclasses import dataclass
from datetime import date, timedelta
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import utcnow_seconds
from app.currency.models import Revaluation, RevaluationStatus
from app.currency.schemas import ExposureOut, RevaluationIn, RevaluationOut
from app.ledger import journals, numbering
from app.ledger.common import Actor, audit
from app.ledger.documents import round_money, tenant_money_places
from app.ledger.exchange import exchange_account
from app.ledger.models import JournalEntry, JournalLine
from app.purchases import bills
from app.purchases.models import Bill, BillKind, BillStatus, VendorPayment
from app.purchases.models import PaymentStatus as VendorPaymentStatus
from app.purchases.settings import find_payable_account
from app.sales import invoices
from app.sales.models import CustomerPayment, Invoice, InvoiceKind, InvoiceStatus, PaymentStatus
from app.sales.settings import find_receivable_account

SOURCE_TYPE = "revaluation"
ZERO = Decimal(0)


def revaluation_label(revaluation: Revaluation) -> str:
    return numbering.label(SOURCE_TYPE, revaluation.number, revaluation)


@dataclass(frozen=True)
class Open:
    """Something open in a foreign currency. An asset is positive, a liability negative."""

    currency: str
    account_id: int
    receivable: bool
    foreign: Decimal
    base: Decimal


def open_items(session: Session) -> list[Open]:
    """Every foreign balance in receivables and payables: unsettled invoices and bills,
    and credit notes and payments not yet put against them.
    """
    found: list[Open] = []

    def add(
        currency: str, account_id: int | None, receivable: bool, f: Decimal, b: Decimal
    ) -> None:
        if account_id is not None and (f or b):
            found.append(Open(currency, account_id, receivable, f, b))

    paid, paid_base = invoices.paid_amounts(session), invoices.paid_amounts(session, base=True)
    credited = invoices.credited_amounts(session)
    credited_base = invoices.credited_amounts(session, base=True)
    applied = invoices.credited_amounts(session, by_credit_note=True)
    applied_base = invoices.credited_amounts(session, by_credit_note=True, base=True)
    for invoice in session.scalars(
        select(Invoice).where(Invoice.status == InvoiceStatus.POSTED, Invoice.currency.is_not(None))
    ):
        key = invoice.id
        if invoice.kind is InvoiceKind.INVOICE:
            foreign = invoice.total - paid.get(key, ZERO) - credited.get(key, ZERO)
            base = invoice.base_total - paid_base.get(key, ZERO) - credited_base.get(key, ZERO)
        else:
            foreign = -(invoice.total - applied.get(key, ZERO))
            base = -(invoice.base_total - applied_base.get(key, ZERO))
        add(invoice.currency or "", invoice.receivable_account_id, True, foreign, base)
    receivable = find_receivable_account(session)
    for payment in session.scalars(
        select(CustomerPayment).where(
            CustomerPayment.status == PaymentStatus.POSTED, CustomerPayment.currency.is_not(None)
        )
    ):
        used = sum((a.amount for a in payment.allocations), ZERO)
        used_base = sum((a.payment_base_amount for a in payment.allocations), ZERO)
        add(
            payment.currency or "",
            None if receivable is None else receivable.id,
            True,
            -(payment.amount - used),
            -(payment.base_amount - used_base),
        )

    paid, paid_base = bills.paid_amounts(session), bills.paid_amounts(session, base=True)
    credited = bills.credited_amounts(session)
    credited_base = bills.credited_amounts(session, base=True)
    applied = bills.credited_amounts(session, by_vendor_credit=True)
    applied_base = bills.credited_amounts(session, by_vendor_credit=True, base=True)
    for bill in session.scalars(
        select(Bill).where(Bill.status == BillStatus.POSTED, Bill.currency.is_not(None))
    ):
        key = bill.id
        if bill.kind is BillKind.BILL:
            foreign = -(bill.total - paid.get(key, ZERO) - credited.get(key, ZERO))
            base = -(bill.base_total - paid_base.get(key, ZERO) - credited_base.get(key, ZERO))
        else:
            foreign = bill.total - applied.get(key, ZERO)
            base = bill.base_total - applied_base.get(key, ZERO)
        add(bill.currency or "", bill.payable_account_id, False, foreign, base)
    payable = find_payable_account(session)
    for vendor_payment in session.scalars(
        select(VendorPayment).where(
            VendorPayment.status == VendorPaymentStatus.POSTED, VendorPayment.currency.is_not(None)
        )
    ):
        used = sum((a.amount for a in vendor_payment.allocations), ZERO)
        used_base = sum((a.payment_base_amount for a in vendor_payment.allocations), ZERO)
        add(
            vendor_payment.currency or "",
            None if payable is None else payable.id,
            False,
            vendor_payment.amount - used,
            vendor_payment.base_amount - used_base,
        )
    return found


def last_rate(session: Session, currency: str) -> Decimal | None:
    """The rate most recently used for `currency`: on a revaluation, an invoice or a bill."""
    revaluation = session.scalar(
        select(Revaluation)
        .where(Revaluation.status == RevaluationStatus.POSTED)
        .order_by(Revaluation.as_of.desc(), Revaluation.id.desc())
        .limit(1)
    )
    candidates: list[tuple[date, Decimal]] = []
    if revaluation is not None and currency in revaluation.rates:
        candidates.append((revaluation.as_of, Decimal(str(revaluation.rates[currency]))))
    invoice = session.execute(
        select(Invoice.invoice_date, Invoice.exchange_rate)
        .where(Invoice.currency == currency)
        .order_by(Invoice.invoice_date.desc(), Invoice.id.desc())
        .limit(1)
    ).first()
    bill = session.execute(
        select(Bill.bill_date, Bill.exchange_rate)
        .where(Bill.currency == currency)
        .order_by(Bill.bill_date.desc(), Bill.id.desc())
        .limit(1)
    ).first()
    candidates += [(row[0], row[1]) for row in (invoice, bill) if row is not None and row[1]]
    return max(candidates)[1] if candidates else None


def exposure(session: Session) -> list[ExposureOut]:
    by_currency: dict[str, list[Decimal]] = {}
    for item in open_items(session):
        row = by_currency.setdefault(item.currency, [ZERO, ZERO, ZERO])
        row[0 if item.receivable else 1] += item.foreign if item.receivable else -item.foreign
        row[2] += item.base
    return [
        ExposureOut(
            currency=currency,
            receivable=row[0],
            payable=row[1],
            booked=row[2],
            last_rate=last_rate(session, currency),
        )
        for currency, row in sorted(by_currency.items())
        if row[0] or row[1]
    ]


def revalue(session: Session, actor: Actor, body: RevaluationIn) -> Revaluation:
    """Restates what is open in foreign currencies at the rates given for `as_of`.

    Posts the unrealised gain or loss on that day, and the opposite entry the day
    after, so only the report for that day shows it.
    """
    places = tenant_money_places(session, actor.tenant_id)
    items = open_items(session)
    missing = sorted({item.currency for item in items} - set(body.rates))
    if missing:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"Enter a rate for {', '.join(missing)}: there are open balances in it",
        )
    by_account: dict[int, Decimal] = {}
    for item in items:
        change = round_money(item.foreign * body.rates[item.currency], places) - item.base
        by_account[item.account_id] = by_account.get(item.account_id, ZERO) + change
    by_account = {account_id: change for account_id, change in by_account.items() if change}
    result = sum(by_account.values(), ZERO)
    if not by_account:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "At these rates nothing changes, so there is nothing to post"
        )

    revaluation = Revaluation(
        number=journals.next_number(session, SOURCE_TYPE),
        as_of=body.as_of,
        rates={currency: f"{rate.normalize():f}" for currency, rate in body.rates.items()},
        result=result,
        created_by_id=actor.user_id,
    )
    session.add(revaluation)
    session.flush()
    label = revaluation_label(revaluation)
    exchange_id = exchange_account(session).id

    def entry(on: date, description: str, sign: int) -> JournalEntry:
        lines = [
            JournalLine(
                account_id=account_id,
                **{("debit" if change * sign > 0 else "credit"): abs(change)},
            )
            for account_id, change in by_account.items()
        ]
        if result:
            lines.append(
                JournalLine(
                    account_id=exchange_id,
                    **{("credit" if result * sign > 0 else "debit"): abs(result)},
                )
            )
        for number, line in enumerate(lines, start=1):
            line.line_no = number
        made = JournalEntry(
            entry_date=on,
            description=description,
            source_type=SOURCE_TYPE,
            source_id=revaluation.id,
            created_by_id=actor.user_id,
            lines=lines,
        )
        session.add(made)
        session.flush()
        journals.post_entry(session, actor, made)
        return made

    posted = entry(body.as_of, f"Currency revaluation {label}", 1)
    undone = entry(body.as_of + timedelta(days=1), f"Currency revaluation {label} taken back", -1)
    revaluation.journal_entry_id = posted.id
    revaluation.reversal_entry_id = undone.id
    session.flush()
    audit(
        session,
        actor,
        "revaluation.posted",
        "revaluation",
        revaluation.id,
        {"number": label, "as_of": str(body.as_of), "result": f"{result:.4f}"},
    )
    return revaluation


def get_revaluation(session: Session, revaluation_id: int, *, lock: bool = False) -> Revaluation:
    statement = select(Revaluation).where(Revaluation.id == revaluation_id)
    if lock:
        statement = statement.with_for_update()
    revaluation = session.scalar(statement)
    if revaluation is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Revaluation not found")
    return revaluation


def void_revaluation(
    session: Session, actor: Actor, revaluation: Revaluation, on: date
) -> Revaluation:
    """Reverses both entries of a revaluation."""
    if revaluation.status is not RevaluationStatus.POSTED:
        raise HTTPException(status.HTTP_409_CONFLICT, "This revaluation is already void")
    label = revaluation_label(revaluation)
    for entry_id in (revaluation.journal_entry_id, revaluation.reversal_entry_id):
        if entry_id is not None:
            entry = journals.get_entry(session, entry_id, lock=True)
            journals.reverse_entry(
                session, actor, entry, on, f"Void of currency revaluation {label}", document=True
            )
    revaluation.status = RevaluationStatus.VOID
    revaluation.voided_at = utcnow_seconds()
    session.flush()
    audit(session, actor, "revaluation.voided", "revaluation", revaluation.id, {"number": label})
    return revaluation


def to_out(revaluation: Revaluation) -> RevaluationOut:
    return RevaluationOut(
        id=revaluation.id,
        number=revaluation.number,
        status=revaluation.status,
        as_of=revaluation.as_of,
        rates={currency: str(rate) for currency, rate in revaluation.rates.items()},
        result=revaluation.result,
        journal_entry_id=revaluation.journal_entry_id,
        reversal_entry_id=revaluation.reversal_entry_id,
    )


def list_revaluations(session: Session) -> list[RevaluationOut]:
    rows = session.scalars(select(Revaluation).order_by(Revaluation.id.desc()).limit(200))
    return [to_out(row) for row in rows]
