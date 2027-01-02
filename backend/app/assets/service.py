"""The fixed asset register, depreciation runs and disposals."""

import calendar
from datetime import date, timedelta
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.assets.models import (
    AssetStatus,
    DepreciationLine,
    DepreciationMethod,
    DepreciationRun,
    FixedAsset,
    RunStatus,
)
from app.assets.schemas import (
    AssetDetailOut,
    AssetHistoryOut,
    AssetIn,
    AssetOut,
    DisposeIn,
    RegisterOut,
    RunLineOut,
    RunOut,
    RunPreviewOut,
    RunSummaryOut,
)
from app.core.db import utcnow_seconds
from app.ledger import journals, numbering
from app.ledger.accounts import has_children
from app.ledger.common import Actor, audit
from app.ledger.documents import round_money, tenant_money_places
from app.ledger.models import Account, AccountType, JournalEntry, JournalLine

RUN = "depreciation"
DISPOSAL = "asset_disposal"
ZERO = Decimal(0)


def run_label(run: DepreciationRun) -> str:
    return numbering.label(RUN, run.number, run)


def month_end(day: date) -> date:
    return day.replace(day=calendar.monthrange(day.year, day.month)[1])


def _months(start: date, end: date) -> int:
    """Months from the one `start` is in to the one `end` is in, counting both."""
    return (end.year - start.year) * 12 + end.month - start.month + 1


# --- Working out depreciation --------------------------------------------------------


def depreciation_due(asset: FixedAsset, through: date, places: int) -> Decimal:
    """What is still to be written off `asset` to bring it up to the month end `through`.

    Straight line aims at the total that should have been written off by then, so
    rounding never builds up and the last month takes whatever is left. Declining
    balance goes month by month from where the asset was last depreciated.
    """
    if asset.status is not AssetStatus.ACTIVE or through < month_end(asset.depreciation_start):
        return ZERO
    if asset.depreciated_through is not None and asset.depreciated_through >= through:
        return ZERO
    depreciable = asset.cost - asset.salvage_value
    left = depreciable - asset.accumulated_depreciation
    if left <= 0:
        return ZERO
    if asset.method is DepreciationMethod.STRAIGHT_LINE:
        life = asset.useful_life_months or 1
        elapsed = min(_months(asset.depreciation_start, through), life)
        target = round_money(depreciable * elapsed / life, places)
        return max(min(target - asset.accumulated_depreciation, left), ZERO)

    rate = (asset.annual_rate or ZERO) / Decimal(1200)
    first = asset.depreciation_start
    if asset.depreciated_through is not None:
        first = asset.depreciated_through + timedelta(days=1)
    due = ZERO
    for _ in range(_months(first, through)):
        book = asset.cost - asset.accumulated_depreciation - due
        month = min(round_money(book * rate, places), left - due)
        if month <= 0:
            break
        due += month
    return due


# --- The register --------------------------------------------------------------------


def _has_history(session: Session, asset_id: int) -> bool:
    found = session.scalar(
        select(DepreciationLine.id).where(DepreciationLine.asset_id == asset_id).limit(1)
    )
    return found is not None


def to_asset_out(session: Session, asset: FixedAsset) -> AssetOut:
    return AssetOut(
        **{
            field: getattr(asset, field)
            for field in AssetOut.model_fields
            if field not in ("book_value", "is_locked")
        },
        book_value=asset.cost - asset.accumulated_depreciation,
        is_locked=asset.status is AssetStatus.DISPOSED or _has_history(session, asset.id),
    )


def to_asset_detail(session: Session, asset: FixedAsset) -> AssetDetailOut:
    rows = session.execute(
        select(DepreciationRun.id, DepreciationRun.number, DepreciationRun.period_end)
        .add_columns(DepreciationLine.amount)
        .join(DepreciationLine, DepreciationLine.run_id == DepreciationRun.id)
        .where(DepreciationLine.asset_id == asset.id, DepreciationRun.status == RunStatus.POSTED)
        .order_by(DepreciationRun.period_end.desc(), DepreciationRun.id.desc())
    ).all()
    return AssetDetailOut(
        **to_asset_out(session, asset).model_dump(),
        history=[
            AssetHistoryOut(
                run_id=row.id, number=row.number, period_end=row.period_end, amount=row.amount
            )
            for row in rows
        ],
    )


def register(session: Session) -> RegisterOut:
    assets = list(session.scalars(select(FixedAsset).order_by(FixedAsset.code)))
    rows = [to_asset_out(session, asset) for asset in assets]
    held = [row for row in rows if row.status is AssetStatus.ACTIVE]
    return RegisterOut(
        assets=rows,
        total_cost=sum((row.cost for row in held), ZERO),
        total_accumulated=sum((row.accumulated_depreciation for row in held), ZERO),
        total_book_value=sum((row.book_value for row in held), ZERO),
    )


def get_asset(session: Session, asset_id: int, *, lock: bool = False) -> FixedAsset:
    statement = select(FixedAsset).where(FixedAsset.id == asset_id)
    if lock:
        statement = statement.with_for_update()
    asset = session.scalar(statement)
    if asset is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Asset not found")
    return asset


def _postable(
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


def _check(session: Session, body: AssetIn, *, except_id: int | None = None) -> None:
    existing = session.scalar(select(FixedAsset.id).where(FixedAsset.code == body.code))
    if existing is not None and existing != except_id:
        raise HTTPException(status.HTTP_409_CONFLICT, f"The code {body.code} is already in use")
    _postable(session, body.asset_account_id, (AccountType.ASSET,), "an asset account")
    _postable(session, body.accumulated_account_id, (AccountType.ASSET,), "an asset account")
    _postable(session, body.expense_account_id, (AccountType.EXPENSE,), "an expense account")
    if body.asset_account_id == body.accumulated_account_id:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Depreciation gathers in an account of its own, not the one that holds the cost",
        )
    if body.depreciated_through is not None and body.depreciated_through != month_end(
        body.depreciated_through
    ):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Depreciation is worked out to a month end"
        )


def _set(asset: FixedAsset, body: AssetIn) -> None:
    asset.code, asset.name = body.code, body.name
    asset.description = body.description or None
    asset.acquired_on = body.acquired_on
    asset.cost, asset.salvage_value = body.cost, body.salvage_value
    asset.method = body.method
    straight = body.method is DepreciationMethod.STRAIGHT_LINE
    asset.useful_life_months = body.useful_life_months if straight else None
    asset.annual_rate = None if straight else body.annual_rate
    asset.depreciation_start = body.depreciation_start or body.acquired_on
    asset.asset_account_id = body.asset_account_id
    asset.accumulated_account_id = body.accumulated_account_id
    asset.expense_account_id = body.expense_account_id
    asset.accumulated_depreciation = body.opening_accumulated_depreciation
    asset.depreciated_through = body.depreciated_through


def create_asset(session: Session, actor: Actor, body: AssetIn) -> FixedAsset:
    _check(session, body)
    asset = FixedAsset()
    _set(asset, body)
    session.add(asset)
    session.flush()
    audit(session, actor, "asset.created", "fixed_asset", asset.id, {"code": asset.code})
    return asset


def update_asset(session: Session, actor: Actor, asset: FixedAsset, body: AssetIn) -> FixedAsset:
    """Changes an asset. Once depreciation is posted only its name and description change."""
    if asset.status is AssetStatus.DISPOSED or _has_history(session, asset.id):
        fixed = (
            "acquired_on",
            "cost",
            "salvage_value",
            "method",
            "useful_life_months",
            "annual_rate",
            "asset_account_id",
            "accumulated_account_id",
            "expense_account_id",
        )
        changed = [field for field in fixed if getattr(body, field) != getattr(asset, field)]
        if (body.depreciation_start or body.acquired_on) != asset.depreciation_start:
            changed.append("depreciation_start")
        if changed or body.code != asset.code:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "Depreciation has been posted for this asset, so only its name and "
                "description can change. Void the depreciation runs first to change more.",
            )
        asset.name, asset.description = body.name, body.description or None
    else:
        _check(session, body, except_id=asset.id)
        _set(asset, body)
    session.flush()
    audit(session, actor, "asset.updated", "fixed_asset", asset.id, {"code": asset.code})
    return asset


def delete_asset(session: Session, actor: Actor, asset: FixedAsset) -> None:
    if asset.status is AssetStatus.DISPOSED or _has_history(session, asset.id):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This asset has postings in the ledger, so it stays on the register",
        )
    audit(session, actor, "asset.deleted", "fixed_asset", asset.id, {"code": asset.code})
    session.delete(asset)


# --- Depreciation runs ---------------------------------------------------------------


def _due_lines(
    session: Session, period_end: date, places: int, *, lock: bool = False
) -> list[tuple[FixedAsset, Decimal]]:
    if period_end != month_end(period_end):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "Depreciation runs up to the last day of a month"
        )
    statement = (
        select(FixedAsset).where(FixedAsset.status == AssetStatus.ACTIVE).order_by(FixedAsset.code)
    )
    if lock:
        statement = statement.with_for_update()
    lines = []
    for asset in session.scalars(statement):
        due = depreciation_due(asset, period_end, places)
        if due > 0:
            lines.append((asset, due))
    return lines


def preview_run(session: Session, period_end: date) -> RunPreviewOut:
    """What a run up to `period_end` would write off, without posting anything."""
    lines = _due_lines(session, period_end, tenant_money_places(session))
    return RunPreviewOut(
        period_end=period_end,
        lines=[
            RunLineOut(asset_id=asset.id, code=asset.code, name=asset.name, amount=due)
            for asset, due in lines
        ],
        total=sum((due for _, due in lines), ZERO),
    )


def post_run(session: Session, actor: Actor, period_end: date) -> DepreciationRun:
    """Writes off every asset up to a month end, in one journal entry dated that day."""
    lines = _due_lines(session, period_end, tenant_money_places(session), lock=True)
    if not lines:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"Nothing is left to depreciate up to {period_end}"
        )
    total = sum((due for _, due in lines), ZERO)
    run = DepreciationRun(
        number=journals.next_number(session, RUN),
        period_end=period_end,
        total=total,
        created_by_id=actor.user_id,
    )
    session.add(run)
    session.flush()
    expense: dict[int, Decimal] = {}
    accumulated: dict[int, Decimal] = {}
    for asset, due in lines:
        run.lines.append(
            DepreciationLine(
                asset_id=asset.id, amount=due, previous_through=asset.depreciated_through
            )
        )
        asset.accumulated_depreciation += due
        asset.depreciated_through = period_end
        expense[asset.expense_account_id] = expense.get(asset.expense_account_id, ZERO) + due
        accumulated[asset.accumulated_account_id] = (
            accumulated.get(asset.accumulated_account_id, ZERO) + due
        )
    label = run_label(run)
    entry = JournalEntry(
        entry_date=period_end,
        description=f"Depreciation {label} to {period_end:%d %B %Y}",
        source_type=RUN,
        source_id=run.id,
        created_by_id=actor.user_id,
        lines=[
            *(
                JournalLine(line_no=number, account_id=account_id, debit=amount)
                for number, (account_id, amount) in enumerate(expense.items(), start=1)
            ),
            *(
                JournalLine(line_no=number, account_id=account_id, credit=amount)
                for number, (account_id, amount) in enumerate(
                    accumulated.items(), start=len(expense) + 1
                )
            ),
        ],
    )
    session.add(entry)
    session.flush()
    journals.post_entry(session, actor, entry)
    run.journal_entry_id = entry.id
    session.flush()
    audit(
        session,
        actor,
        "depreciation.posted",
        "depreciation_run",
        run.id,
        {"number": label, "period_end": str(period_end), "total": f"{total:.4f}"},
    )
    return run


def get_run(session: Session, run_id: int, *, lock: bool = False) -> DepreciationRun:
    statement = select(DepreciationRun).where(DepreciationRun.id == run_id)
    if lock:
        statement = statement.with_for_update()
    run = session.scalar(statement)
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Depreciation run not found")
    return run


def void_run(session: Session, actor: Actor, run: DepreciationRun, on: date) -> DepreciationRun:
    """Takes a run back. Only the latest can go: later ones were worked out on top of it."""
    if run.status is not RunStatus.POSTED:
        raise HTTPException(status.HTTP_409_CONFLICT, "This run is already void")
    later = session.scalar(
        select(DepreciationRun.id)
        .where(DepreciationRun.status == RunStatus.POSTED, DepreciationRun.id > run.id)
        .limit(1)
    )
    if later is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "Void the later depreciation runs first, the newest first"
        )
    assets = {
        asset.id: asset
        for asset in session.scalars(
            select(FixedAsset)
            .where(FixedAsset.id.in_([line.asset_id for line in run.lines]))
            .with_for_update()
        )
    }
    for line in run.lines:
        asset = assets[line.asset_id]
        if asset.status is AssetStatus.DISPOSED:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                f"{asset.code} {asset.name} has been disposed of since. Undo the disposal first.",
            )
        asset.accumulated_depreciation -= line.amount
        asset.depreciated_through = line.previous_through
    label = run_label(run)
    if run.journal_entry_id is not None:
        entry = journals.get_entry(session, run.journal_entry_id, lock=True)
        journals.reverse_entry(
            session, actor, entry, on, f"Void of depreciation {label}", document=True
        )
    run.status = RunStatus.VOID
    run.voided_at = utcnow_seconds()
    session.flush()
    audit(session, actor, "depreciation.voided", "depreciation_run", run.id, {"number": label})
    return run


def _run_fields(run: DepreciationRun) -> dict:  # type: ignore[type-arg]
    return {
        "id": run.id,
        "number": run.number,
        "status": run.status,
        "period_end": run.period_end,
        "total": run.total,
        "journal_entry_id": run.journal_entry_id,
    }


def list_runs(session: Session) -> list[RunSummaryOut]:
    runs = session.scalars(select(DepreciationRun).order_by(DepreciationRun.id.desc()).limit(200))
    return [RunSummaryOut(**_run_fields(run)) for run in runs]


def to_run_out(session: Session, run: DepreciationRun) -> RunOut:
    assets = {
        asset.id: asset
        for asset in session.scalars(
            select(FixedAsset).where(FixedAsset.id.in_([line.asset_id for line in run.lines]))
        )
    }
    return RunOut(
        **_run_fields(run),
        created_at=run.created_at,
        voided_at=run.voided_at,
        lines=[
            RunLineOut(
                asset_id=line.asset_id,
                code=assets[line.asset_id].code,
                name=assets[line.asset_id].name,
                amount=line.amount,
            )
            for line in run.lines
        ],
    )


# --- Disposal ------------------------------------------------------------------------


def dispose(session: Session, actor: Actor, asset: FixedAsset, body: DisposeIn) -> FixedAsset:
    """Takes an asset off the books: its cost and its depreciation go, what it was sold
    for comes in, and the difference is a gain or a loss.
    """
    if asset.status is not AssetStatus.ACTIVE:
        raise HTTPException(status.HTTP_409_CONFLICT, "This asset has already been disposed of")
    if body.disposed_on < asset.acquired_on:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, "It cannot be disposed of before it was acquired"
        )
    if asset.depreciated_through is not None and body.disposed_on < asset.depreciated_through:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"Depreciation is posted up to {asset.depreciated_through}. Void the runs after "
            "the disposal date first.",
        )
    difference = body.proceeds + asset.accumulated_depreciation - asset.cost
    lines = [JournalLine(account_id=asset.asset_account_id, credit=asset.cost)]
    if asset.accumulated_depreciation:
        lines.append(
            JournalLine(
                account_id=asset.accumulated_account_id, debit=asset.accumulated_depreciation
            )
        )
    if body.proceeds:
        if body.proceeds_account_id is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, "Choose the account the money went to"
            )
        if body.proceeds_account_id in (asset.asset_account_id, asset.accumulated_account_id):
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "The money cannot go to the asset's own accounts",
            )
        money = _postable(
            session,
            body.proceeds_account_id,
            (AccountType.ASSET,),
            "an asset account, such as a bank account or receivables",
        )
        lines.append(JournalLine(account_id=money.id, debit=body.proceeds))
    if difference:
        if body.gain_loss_account_id is None:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"There is a {'gain' if difference > 0 else 'loss'} of {abs(difference):.2f}. "
                "Choose the account it goes to.",
            )
        result = _postable(
            session,
            body.gain_loss_account_id,
            (AccountType.INCOME, AccountType.EXPENSE),
            "an income or expense account",
        )
        side = "credit" if difference > 0 else "debit"
        lines.append(JournalLine(account_id=result.id, **{side: abs(difference)}))
    for number, line in enumerate(lines, start=1):
        line.line_no = number
    entry = JournalEntry(
        entry_date=body.disposed_on,
        description=f"Disposal of {asset.code} {asset.name}"[:500],
        source_type=DISPOSAL,
        source_id=asset.id,
        created_by_id=actor.user_id,
        lines=lines,
    )
    session.add(entry)
    session.flush()
    journals.post_entry(session, actor, entry)
    asset.status = AssetStatus.DISPOSED
    asset.disposed_on = body.disposed_on
    asset.disposal_proceeds = body.proceeds
    asset.disposal_entry_id = entry.id
    session.flush()
    audit(
        session,
        actor,
        "asset.disposed",
        "fixed_asset",
        asset.id,
        {"code": asset.code, "proceeds": f"{body.proceeds:.4f}", "result": f"{difference:.4f}"},
    )
    return asset


def undo_disposal(session: Session, actor: Actor, asset: FixedAsset, on: date) -> FixedAsset:
    """Reverses the disposal entry and puts the asset back on the register."""
    if asset.status is not AssetStatus.DISPOSED or asset.disposal_entry_id is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "This asset has not been disposed of")
    entry = journals.get_entry(session, asset.disposal_entry_id, lock=True)
    journals.reverse_entry(
        session, actor, entry, on, f"Disposal of {asset.code} undone"[:500], document=True
    )
    asset.status = AssetStatus.ACTIVE
    asset.disposed_on = None
    asset.disposal_proceeds = None
    asset.disposal_entry_id = None
    session.flush()
    audit(session, actor, "asset.disposal_undone", "fixed_asset", asset.id, {"code": asset.code})
    return asset
