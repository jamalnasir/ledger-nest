"""Loans: the repayment schedule, and posting the money received and each instalment."""

import calendar
from dataclasses import dataclass
from datetime import date
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import utcnow_seconds
from app.ledger import journals
from app.ledger.accounts import has_children
from app.ledger.common import Actor, audit
from app.ledger.documents import round_money, tenant_money_places
from app.ledger.models import Account, AccountType, JournalEntry, JournalLine
from app.loans.models import Loan, LoanPayment, LoanPaymentStatus
from app.loans.schemas import InstalmentOut, LoanIn, LoanOut, LoanPaymentIn, LoanSummaryOut

SOURCE_TYPE = "loan"
ZERO = Decimal(0)


@dataclass(frozen=True)
class Instalment:
    number: int
    due_date: date
    principal: Decimal
    interest: Decimal
    balance: Decimal


def add_months(day: date, months: int) -> date:
    """The same day `months` later, or the last day of that month if it is shorter."""
    index = day.year * 12 + day.month - 1 + months
    year, month = divmod(index, 12)
    return date(year, month + 1, min(day.day, calendar.monthrange(year, month + 1)[1]))


def schedule(loan: Loan, places: int) -> list[Instalment]:
    """Equal monthly payments: interest on what is still owed, the rest repays the loan.

    The last instalment repays whatever is left, so rounding never leaves a balance.
    """
    rate = loan.annual_rate / Decimal(1200)
    months = loan.term_months
    if rate:
        payment = round_money(loan.principal * rate / (1 - (1 + rate) ** -months), places)
    else:
        payment = round_money(loan.principal / months, places)
    balance = loan.principal
    rows = []
    for number in range(1, months + 1):
        interest = round_money(balance * rate, places)
        principal = balance if number == months else min(payment - interest, balance)
        balance -= principal
        rows.append(
            Instalment(number, add_months(loan.start_date, number), principal, interest, balance)
        )
    return rows


def _posted(loan: Loan) -> list[LoanPayment]:
    return [p for p in loan.payments if p.status is LoanPaymentStatus.POSTED]


def _account(session: Session, account_id: int, kind: AccountType, words: str) -> Account:
    account = session.scalar(select(Account).where(Account.id == account_id))
    if account is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Account not found")
    if account.type is not kind:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"{account.code} {account.name} is not {words}"
        )
    if not account.is_active or has_children(session, account.id):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Choose an active account with no accounts under it",
        )
    return account


def get_loan(session: Session, loan_id: int, *, lock: bool = False) -> Loan:
    statement = select(Loan).where(Loan.id == loan_id)
    if lock:
        statement = statement.with_for_update()
    loan = session.scalar(statement)
    if loan is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Loan not found")
    return loan


def _summary(loan: Loan, rows: list[Instalment]) -> dict:  # type: ignore[type-arg]
    paid = _posted(loan)
    return {
        "id": loan.id,
        "name": loan.name,
        "lender": loan.lender,
        "principal": loan.principal,
        "annual_rate": loan.annual_rate,
        "term_months": loan.term_months,
        "start_date": loan.start_date,
        "liability_account_id": loan.liability_account_id,
        "interest_account_id": loan.interest_account_id,
        "receipt_entry_id": loan.receipt_entry_id,
        "outstanding": loan.principal - sum((p.principal for p in paid), ZERO),
        "paid_instalments": len(paid),
        "next_due": rows[len(paid)].due_date if len(paid) < len(rows) else None,
    }


def list_loans(session: Session) -> list[LoanSummaryOut]:
    places = tenant_money_places(session)
    loans = session.scalars(select(Loan).order_by(Loan.start_date.desc(), Loan.id.desc()))
    return [LoanSummaryOut(**_summary(loan, schedule(loan, places))) for loan in loans]


def to_loan_out(session: Session, loan: Loan) -> LoanOut:
    rows = schedule(loan, tenant_money_places(session))
    paid = {payment.instalment: payment for payment in _posted(loan)}
    return LoanOut(
        **_summary(loan, rows),
        total_interest=sum((row.interest for row in rows), ZERO),
        schedule=[
            InstalmentOut(
                instalment=row.number,
                due_date=row.due_date,
                payment=row.principal + row.interest,
                principal=row.principal,
                interest=row.interest,
                balance=row.balance,
                paid_on=paid[row.number].payment_date if row.number in paid else None,
                payment_id=paid[row.number].id if row.number in paid else None,
                journal_entry_id=paid[row.number].journal_entry_id if row.number in paid else None,
            )
            for row in rows
        ],
    )


def create_loan(session: Session, actor: Actor, body: LoanIn) -> Loan:
    """Puts a loan on file. With a deposit account, also posts the money received."""
    if session.scalar(select(Loan.id).where(Loan.name == body.name)) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, f"There is already a loan named {body.name}")
    liability = _account(
        session, body.liability_account_id, AccountType.LIABILITY, "a liability account"
    )
    interest = _account(
        session, body.interest_account_id, AccountType.EXPENSE, "an expense account"
    )
    loan = Loan(
        name=body.name,
        lender=body.lender or None,
        principal=body.principal,
        annual_rate=body.annual_rate,
        term_months=body.term_months,
        start_date=body.start_date,
        liability_account_id=liability.id,
        interest_account_id=interest.id,
    )
    session.add(loan)
    session.flush()
    if body.deposit_account_id is not None:
        deposit = _account(
            session, body.deposit_account_id, AccountType.ASSET, "an asset account, such as a bank"
        )
        entry = JournalEntry(
            entry_date=loan.start_date,
            description=f"Loan received: {loan.name}"[:500],
            source_type=SOURCE_TYPE,
            source_id=loan.id,
            created_by_id=actor.user_id,
            lines=[
                JournalLine(line_no=1, account_id=deposit.id, debit=loan.principal),
                JournalLine(line_no=2, account_id=liability.id, credit=loan.principal),
            ],
        )
        session.add(entry)
        session.flush()
        journals.post_entry(session, actor, entry)
        loan.receipt_entry_id = entry.id
        session.flush()
    audit(
        session,
        actor,
        "loan.created",
        "loan",
        loan.id,
        {"name": loan.name, "principal": f"{loan.principal:.4f}"},
    )
    return loan


def delete_loan(session: Session, actor: Actor, loan: Loan, on: date) -> None:
    """Removes a loan with no instalments paid, reversing the entry for the money received."""
    if _posted(loan):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "Instalments have been paid on this loan. Void them first, the newest first.",
        )
    if loan.receipt_entry_id is not None:
        entry = journals.get_entry(session, loan.receipt_entry_id, lock=True)
        journals.reverse_entry(
            session, actor, entry, on, f"Loan removed: {loan.name}"[:500], document=True
        )
        loan.receipt_entry_id = None
        session.flush()
    audit(session, actor, "loan.deleted", "loan", loan.id, {"name": loan.name})
    session.delete(loan)


def pay_instalment(session: Session, actor: Actor, loan: Loan, body: LoanPaymentIn) -> LoanPayment:
    """Pays the next instalment: the loan goes down by its principal, and its interest
    is an expense.
    """
    rows = schedule(loan, tenant_money_places(session, actor.tenant_id))
    paid = len(_posted(loan))
    if paid >= len(rows):
        raise HTTPException(status.HTTP_409_CONFLICT, "This loan is fully repaid")
    row = rows[paid]
    source = _account(
        session, body.paid_from_account_id, AccountType.ASSET, "an asset account, such as a bank"
    )
    payment = LoanPayment(
        instalment=row.number,
        payment_date=body.payment_date,
        principal=row.principal,
        interest=row.interest,
        paid_from_account_id=source.id,
        created_by_id=actor.user_id,
    )
    loan.payments.append(payment)
    session.flush()
    lines = [JournalLine(account_id=loan.liability_account_id, debit=row.principal)]
    if row.interest:
        lines.append(JournalLine(account_id=loan.interest_account_id, debit=row.interest))
    lines.append(JournalLine(account_id=source.id, credit=row.principal + row.interest))
    for number, line in enumerate(lines, start=1):
        line.line_no = number
    entry = JournalEntry(
        entry_date=body.payment_date,
        description=f"Loan {loan.name}: instalment {row.number} of {len(rows)}"[:500],
        source_type=SOURCE_TYPE,
        source_id=loan.id,
        created_by_id=actor.user_id,
        lines=lines,
    )
    session.add(entry)
    session.flush()
    journals.post_entry(session, actor, entry)
    payment.journal_entry_id = entry.id
    session.flush()
    audit(
        session,
        actor,
        "loan.instalment_paid",
        "loan",
        loan.id,
        {"name": loan.name, "instalment": row.number},
    )
    return payment


def void_last_payment(session: Session, actor: Actor, loan: Loan, on: date) -> LoanPayment:
    """Takes back the newest instalment paid. Earlier ones stay until it is gone."""
    paid = _posted(loan)
    if not paid:
        raise HTTPException(status.HTTP_409_CONFLICT, "No instalment has been paid on this loan")
    payment = paid[-1]
    if payment.journal_entry_id is not None:
        entry = journals.get_entry(session, payment.journal_entry_id, lock=True)
        journals.reverse_entry(
            session,
            actor,
            entry,
            on,
            f"Void of loan {loan.name}, instalment {payment.instalment}"[:500],
            document=True,
        )
    payment.status = LoanPaymentStatus.VOID
    payment.voided_at = utcnow_seconds()
    session.flush()
    audit(
        session,
        actor,
        "loan.instalment_voided",
        "loan",
        loan.id,
        {"name": loan.name, "instalment": payment.instalment},
    )
    return payment
