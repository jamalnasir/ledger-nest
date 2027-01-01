"""Small helpers for documents that post to the ledger, such as invoices and bills."""

from decimal import ROUND_HALF_UP, Decimal

from sqlalchemy.orm import Session

from app.tenancy.models import Tenant

# Currencies whose smallest unit is not a hundredth. Everything else uses two places.
_NO_DECIMALS = {"BIF", "CLP", "DJF", "GNF", "ISK", "JPY", "KMF", "KRW", "PYG", "RWF", "UGX"} | {
    "VND",
    "VUV",
    "XAF",
    "XOF",
    "XPF",
}
_THREE_DECIMALS = {"BHD", "IQD", "JOD", "KWD", "LYD", "OMR", "TND"}


def money_places(currency: str) -> int:
    """How many decimal places amounts in `currency` are rounded to."""
    if currency in _NO_DECIMALS:
        return 0
    return 3 if currency in _THREE_DECIMALS else 2


def tenant_money_places(session: Session, tenant_id: int) -> int:
    tenant = session.get(Tenant, tenant_id)
    return money_places(tenant.base_currency if tenant else "USD")


def round_money(value: Decimal, places: int) -> Decimal:
    """Rounds half up, the way amounts on an invoice are usually rounded."""
    return value.quantize(Decimal(1).scaleb(-places), rounding=ROUND_HALF_UP)


def document_label(prefix: str, number: int | None) -> str:
    """INV-0007 for a numbered document, or "draft" before it has a number."""
    return "draft" if number is None else f"{prefix}-{number:04d}"
