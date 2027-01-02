"""Branches and departments: optional tags on entries, for reports by part of the company."""

from typing import cast

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ledger.common import Actor, audit
from app.ledger.models import Branch, Department, JournalLine
from app.ledger.schemas import DimensionIn, DimensionOut

Dimension = type[Branch] | type[Department]
_NAMES = {Branch: "branch", Department: "department"}
_LINE_COLUMNS = {Branch: JournalLine.branch_id, Department: JournalLine.department_id}


def to_out(row: Branch | Department) -> DimensionOut:
    return DimensionOut(id=row.id, code=row.code, name=row.name, is_active=row.is_active)


def list_all(session: Session, model: Dimension) -> list[DimensionOut]:
    rows = session.scalars(select(model).order_by(model.code)).all()
    return [to_out(cast("Branch | Department", row)) for row in rows]


def get(session: Session, model: Dimension, row_id: int) -> Branch | Department:
    row = cast(
        "Branch | Department | None",
        session.scalar(select(model).where(model.id == row_id).with_for_update()),
    )
    if row is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{_NAMES[model].capitalize()} not found")
    return row


def _check_code_is_free(
    session: Session, model: Dimension, code: str, except_id: int | None = None
) -> None:
    existing = session.scalar(select(model.id).where(model.code == code))
    if existing is not None and existing != except_id:
        raise HTTPException(status.HTTP_409_CONFLICT, f"The code {code} is already in use")


def create(session: Session, actor: Actor, model: Dimension, body: DimensionIn) -> DimensionOut:
    _check_code_is_free(session, model, body.code)
    row = model(code=body.code, name=body.name, is_active=body.is_active)
    session.add(row)
    session.flush()
    name = _NAMES[model]
    audit(session, actor, f"{name}.created", name, row.id, {"code": row.code, "name": row.name})
    return to_out(row)


def update(
    session: Session, actor: Actor, model: Dimension, row_id: int, body: DimensionIn
) -> DimensionOut:
    row = get(session, model, row_id)
    _check_code_is_free(session, model, body.code, except_id=row.id)
    row.code, row.name, row.is_active = body.code, body.name, body.is_active
    session.flush()
    name = _NAMES[model]
    audit(session, actor, f"{name}.updated", name, row.id, {"code": row.code, "name": row.name})
    return to_out(row)


def delete(session: Session, actor: Actor, model: Dimension, row_id: int) -> None:
    """Only a branch or department with no entries can be deleted; others are made inactive."""
    row = get(session, model, row_id)
    used = session.scalar(select(JournalLine.id).where(_LINE_COLUMNS[model] == row.id).limit(1))
    name = _NAMES[model]
    if used is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"This {name} has journal entries. Make it inactive instead of deleting it.",
        )
    audit(session, actor, f"{name}.deleted", name, row.id, {"code": row.code, "name": row.name})
    session.delete(row)


def check_tags(
    session: Session, branch_ids: set[int | None], department_ids: set[int | None]
) -> None:
    """Refuses a branch or department that does not exist in this company or is inactive."""
    for model, wanted in ((Branch, branch_ids), (Department, department_ids)):
        ids = {row_id for row_id in wanted if row_id is not None}
        if not ids:
            continue
        found = set(session.scalars(select(model.id).where(model.id.in_(ids), model.is_active)))
        if ids - found:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                f"Unknown or inactive {_NAMES[model]}",
            )
