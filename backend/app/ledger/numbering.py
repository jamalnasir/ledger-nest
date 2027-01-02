"""How a company's documents are numbered: the prefix, the digits, the next number."""

from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session, object_session

from app.ledger.common import Actor, audit
from app.ledger.models import DocumentSequence
from app.ledger.schemas import NumberingIn, NumberingOut
from app.tenancy.companies import active_company
from app.tenancy.models import Company

# Sequence name: what it is called on screen, and the prefix it starts with.
SEQUENCES: dict[str, tuple[str, str]] = {
    "invoice": ("Invoices", "INV"),
    "credit_note": ("Credit notes", "CN"),
    "quotation": ("Quotations", "QUO"),
    "customer_payment": ("Payments received", "PAY"),
    "bill": ("Bills", "BILL"),
    "vendor_credit": ("Vendor credits", "VC"),
    "vendor_payment": ("Payments made", "VPAY"),
    "purchase_order": ("Purchase orders", "PO"),
    "expense": ("Expenses", "EXP"),
    "stock_adjustment": ("Stock adjustments", "ADJ"),
    "stock_transfer": ("Stock transfers", "TRF"),
    "depreciation": ("Depreciation runs", "DEP"),
    "revaluation": ("Currency revaluations", "REV"),
    "payroll": ("Payroll runs", "PR"),
}
DEFAULT_PADDING = 4


def formats_of(company: Company) -> dict[str, dict[str, Any]]:
    """Prefix and digits of every kind of document, the company's own or the defaults."""
    own = company.number_formats or {}
    return {
        name: {
            "prefix": str(own.get(name, {}).get("prefix", prefix)),
            "padding": int(own.get(name, {}).get("padding", DEFAULT_PADDING)),
        }
        for name, (_, prefix) in SEQUENCES.items()
    }


def _formats(session: Session) -> dict[str, dict[str, Any]]:
    # Looked up once per request and company; labels are asked for row by row.
    cache: dict[int, dict[str, dict[str, Any]]] = session.info.setdefault("number_formats", {})
    company = active_company(session)
    if company.id not in cache:
        cache[company.id] = formats_of(company)
    return cache[company.id]


def format_number(prefix: str, padding: int, number: int) -> str:
    digits = str(number).zfill(padding)
    return f"{prefix}-{digits}" if prefix else digits


def label(name: str, number: int | None, of: object) -> str:
    """INV-0007 for a numbered document, or "draft" before it has a number.

    `of` is the document; the format comes from the company its session works in.
    """
    if number is None:
        return "draft"
    session = object_session(of)
    chosen: dict[str, Any] = (
        _formats(session)[name]
        if session is not None
        else {"prefix": SEQUENCES[name][1], "padding": DEFAULT_PADDING}
    )
    return format_number(chosen["prefix"], chosen["padding"], number)


def list_numbering(session: Session) -> list[NumberingOut]:
    formats = formats_of(active_company(session))
    next_numbers = dict(
        session.execute(select(DocumentSequence.name, DocumentSequence.next_number)).all()
    )
    return [
        NumberingOut(
            name=name,
            label=title,
            prefix=formats[name]["prefix"],
            padding=formats[name]["padding"],
            next_number=next_numbers.get(name, 1),
            example=format_number(
                formats[name]["prefix"], formats[name]["padding"], next_numbers.get(name, 1)
            ),
        )
        for name, (title, _) in SEQUENCES.items()
    ]


def update_numbering(session: Session, actor: Actor, body: list[NumberingIn]) -> list[NumberingOut]:
    """Changes prefixes and digits, and may move a next number forward.

    A next number never goes back: that could give two documents the same number.
    """
    company = active_company(session)
    formats = formats_of(company)
    changes: dict[str, Any] = {}
    for row in body:
        if row.name not in SEQUENCES:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT, f"Unknown kind of document: {row.name}"
            )
        wanted = {"prefix": row.prefix, "padding": row.padding}
        if wanted != formats[row.name]:
            changes[row.name] = wanted
            formats[row.name] = wanted
        if row.next_number is not None:
            sequence = session.scalar(
                select(DocumentSequence).where(DocumentSequence.name == row.name).with_for_update()
            )
            current = sequence.next_number if sequence else 1
            if row.next_number < current:
                raise HTTPException(
                    status.HTTP_409_CONFLICT,
                    f"The next number for {SEQUENCES[row.name][0].lower()} is already {current}; "
                    "it can only go up",
                )
            if row.next_number > current:
                if sequence is None:
                    session.add(DocumentSequence(name=row.name, next_number=row.next_number))
                else:
                    sequence.next_number = row.next_number
                changes.setdefault(row.name, {})["next_number"] = row.next_number
    prefixes = [chosen["prefix"] for chosen in formats.values()]
    if len(set(prefixes)) != len(prefixes):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            "Two kinds of document cannot share a prefix",
        )
    if changes:
        company.number_formats = formats
        session.info.pop("number_formats", None)
        audit(session, actor, "numbering.updated", "company", company.id, changes)
    session.flush()
    return list_numbering(session)
