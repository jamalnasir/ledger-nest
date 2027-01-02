"""Taking payroll runs in, and posting them to the ledger."""

from datetime import date
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.approvals.service import check_approved
from app.core.db import utcnow_seconds
from app.ledger import journals, numbering
from app.ledger.accounts import has_children
from app.ledger.approvals import check_second_person
from app.ledger.common import Actor, audit
from app.ledger.models import Account, AccountType, JournalEntry, JournalLine
from app.payroll.models import PayrollLine, PayrollRun, PayrollStatus
from app.payroll.schemas import (
    PayrollLineOut,
    PayrollPostIn,
    PayrollRunIn,
    PayrollRunOut,
    PayrollSummaryOut,
)

SOURCE_TYPE = "payroll"
ZERO = Decimal(0)


def run_label(run: PayrollRun) -> str:
    return numbering.label(SOURCE_TYPE, run.number, run)


def get_run(session: Session, run_id: int, *, lock: bool = False) -> PayrollRun:
    statement = select(PayrollRun).where(PayrollRun.id == run_id)
    if lock:
        statement = statement.with_for_update()
    run = session.scalar(statement)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Payroll run not found")
    return run


def find_received(session: Session, source: str, external_id: str | None) -> PayrollRun | None:
    """The run already taken in with this id from this source, if there is one."""
    if external_id is None:
        return None
    return session.scalar(
        select(PayrollRun).where(PayrollRun.source == source, PayrollRun.external_id == external_id)
    )


def receive(session: Session, actor: Actor, body: PayrollRunIn) -> PayrollRun:
    """Takes a run in as a draft. Nothing is posted until someone checks and posts it."""
    run = PayrollRun(
        period_start=body.period_start,
        period_end=body.period_end,
        pay_date=body.pay_date,
        source=body.source,
        external_id=body.external_id or None,
        notes=body.notes or None,
        gross=sum((line.gross for line in body.lines), ZERO),
        deductions=sum((line.deductions for line in body.lines), ZERO),
        employer_cost=sum((line.employer_cost for line in body.lines), ZERO),
        created_by_id=actor.user_id,
        lines=[
            PayrollLine(
                line_no=number,
                employee_code=line.employee_code or None,
                employee_name=line.employee_name,
                gross=line.gross,
                deductions=line.deductions,
                employer_cost=line.employer_cost,
            )
            for number, line in enumerate(body.lines, start=1)
        ],
    )
    run.net = run.gross - run.deductions
    session.add(run)
    session.flush()
    audit(
        session,
        actor,
        "payroll.received",
        "payroll_run",
        run.id,
        {"source": run.source, "period_end": str(run.period_end), "gross": f"{run.gross:.4f}"},
    )
    return run


def delete_draft(session: Session, actor: Actor, run: PayrollRun) -> None:
    if run.status is not PayrollStatus.DRAFT:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Only a draft run can be deleted. Void a posted one instead."
        )
    audit(session, actor, "payroll.deleted", "payroll_run", run.id, {"source": run.source})
    session.delete(run)


def _account(
    session: Session, account_id: int, kinds: tuple[AccountType, ...], words: str
) -> Account:
    account = session.scalar(select(Account).where(Account.id == account_id))
    if account is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "Account not found")
    if account.type not in kinds:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"{account.code} {account.name} is not {words}"
        )
    if not account.is_active or has_children(session, account.id):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Choose an active account with no accounts under it",
        )
    return account


def post_run(session: Session, actor: Actor, run: PayrollRun, body: PayrollPostIn) -> PayrollRun:
    """Posts a run: gross pay and employer costs are expenses; what was taken off and
    the employer costs are owed to the tax office and others; net pay goes to the bank,
    or to a liability until it is paid.
    """
    if run.status is not PayrollStatus.DRAFT:
        raise HTTPException(status.HTTP_409_CONFLICT, "This run is already posted")
    check_second_person(session, actor, run.created_by_id, "payroll run")
    check_approved(session, "payroll", run.id, run.gross + run.employer_cost)
    if run.gross + run.employer_cost <= 0:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "This run comes to nothing, so it cannot be posted",
        )
    salary = _account(session, body.salary_account_id, (AccountType.EXPENSE,), "an expense account")
    employer = _account(
        session, body.employer_cost_account_id, (AccountType.EXPENSE,), "an expense account"
    )
    owed = _account(
        session, body.liability_account_id, (AccountType.LIABILITY,), "a liability account"
    )
    net_pay = _account(
        session,
        body.net_pay_account_id,
        (AccountType.ASSET, AccountType.LIABILITY),
        "a bank account or a liability account",
    )
    run.number = journals.next_number(session, SOURCE_TYPE)
    label = run_label(run)
    amounts: dict[tuple[int, str], Decimal] = {}

    def add(account: Account, side: str, amount: Decimal) -> None:
        if amount:
            amounts[(account.id, side)] = amounts.get((account.id, side), ZERO) + amount

    add(salary, "debit", run.gross)
    add(employer, "debit", run.employer_cost)
    add(owed, "credit", run.deductions + run.employer_cost)
    add(net_pay, "credit", run.net)
    entry = JournalEntry(
        entry_date=run.pay_date,
        description=f"Payroll {label}: {run.period_start:%d %b %Y} to {run.period_end:%d %b %Y}",
        reference=run.external_id,
        source_type=SOURCE_TYPE,
        source_id=run.id,
        created_by_id=actor.user_id,
        lines=[
            JournalLine(line_no=number, account_id=account_id, **{side: amount})
            for number, ((account_id, side), amount) in enumerate(amounts.items(), start=1)
        ],
    )
    session.add(entry)
    session.flush()
    journals.post_entry(session, actor, entry)
    run.status = PayrollStatus.POSTED
    run.journal_entry_id = entry.id
    run.posted_at = utcnow_seconds()
    session.flush()
    audit(
        session,
        actor,
        "payroll.posted",
        "payroll_run",
        run.id,
        {"number": label, "gross": f"{run.gross:.4f}", "net": f"{run.net:.4f}"},
    )
    return run


def void_run(session: Session, actor: Actor, run: PayrollRun, on: date) -> PayrollRun:
    if run.status is not PayrollStatus.POSTED or run.journal_entry_id is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "Only a posted run can be voided")
    label = run_label(run)
    entry = journals.get_entry(session, run.journal_entry_id, lock=True)
    journals.reverse_entry(session, actor, entry, on, f"Void of payroll {label}", document=True)
    run.status = PayrollStatus.VOID
    run.voided_at = utcnow_seconds()
    session.flush()
    audit(session, actor, "payroll.voided", "payroll_run", run.id, {"number": label})
    return run


def _summary(run: PayrollRun, employees: int) -> dict:  # type: ignore[type-arg]
    return {
        "id": run.id,
        "number": run.number,
        "status": run.status,
        "period_start": run.period_start,
        "period_end": run.period_end,
        "pay_date": run.pay_date,
        "source": run.source,
        "external_id": run.external_id,
        "employees": employees,
        "gross": run.gross,
        "deductions": run.deductions,
        "employer_cost": run.employer_cost,
        "net": run.net,
    }


def list_runs(session: Session) -> list[PayrollSummaryOut]:
    runs = list(
        session.scalars(
            select(PayrollRun)
            .order_by(PayrollRun.period_end.desc(), PayrollRun.id.desc())
            .limit(200)
        )
    )
    counts = dict(
        session.execute(
            select(PayrollLine.run_id, func.count(PayrollLine.id))
            .where(PayrollLine.run_id.in_([run.id for run in runs]))
            .group_by(PayrollLine.run_id)
        ).all()
    )
    return [PayrollSummaryOut(**_summary(run, counts.get(run.id, 0))) for run in runs]


def to_run_out(run: PayrollRun) -> PayrollRunOut:
    return PayrollRunOut(
        **_summary(run, len(run.lines)),
        notes=run.notes,
        journal_entry_id=run.journal_entry_id,
        created_at=run.created_at,
        posted_at=run.posted_at,
        voided_at=run.voided_at,
        lines=[
            PayrollLineOut(
                id=line.id,
                line_no=line.line_no,
                employee_code=line.employee_code,
                employee_name=line.employee_name,
                gross=line.gross,
                deductions=line.deductions,
                employer_cost=line.employer_cost,
                net=line.gross - line.deductions,
            )
            for line in run.lines
        ],
    )
