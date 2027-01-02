"""The companies of an organisation."""

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import RequestInfo, record_audit
from app.tenancy.context import require_company_id
from app.tenancy.models import Company, Tenant
from app.tenancy.schemas import CompanyIn, CompanyOut


def to_company_out(company: Company) -> CompanyOut:
    # Imported here: the ledger's modules import this one.
    from app.ledger.numbering import formats_of  # noqa: PLC0415

    out = CompanyOut.model_validate(company, from_attributes=True)
    out.number_formats = formats_of(company)
    return out


def list_companies(session: Session) -> list[Company]:
    """The active tenant's companies, the first one made first."""
    return list(session.scalars(select(Company).order_by(Company.id)))


def get_company(session: Session, company_id: int, *, lock: bool = False) -> Company:
    statement = select(Company).where(Company.id == company_id)
    if lock:
        statement = statement.with_for_update()
    company = session.scalar(statement)
    if company is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Company not found")
    return company


def active_company(session: Session) -> Company:
    """The company the session is working in."""
    return session.scalars(select(Company).where(Company.id == require_company_id(session))).one()


def company_currency(session: Session) -> str:
    return active_company(session).base_currency


def _check_name_is_free(session: Session, name: str, *, except_id: int | None = None) -> None:
    existing = session.scalar(select(Company.id).where(Company.name == name))
    if existing is not None and existing != except_id:
        raise HTTPException(status.HTTP_409_CONFLICT, f"There is already a company named {name}")


def _apply_profile(company: Company, body: CompanyIn) -> None:
    company.name = body.name
    company.legal_name = body.legal_name or None
    company.tax_number = body.tax_number or None
    company.tax_name = body.tax_name or None
    company.tax_number_label = body.tax_number_label or None
    company.address = body.address or None
    company.city = body.city or None
    company.country = body.country or None
    company.phone = body.phone or None
    company.email = body.email or None
    company.website = body.website or None


def add_company(session: Session, tenant: Tenant, body: CompanyIn) -> Company:
    """Adds a company row. The caller sets up its ledger and records the audit entry."""
    _check_name_is_free(session, body.name)
    company = Company(
        tenant_id=tenant.id,
        base_currency=body.base_currency,
        require_second_person=body.require_second_person,
        ai_enabled=body.ai_enabled,
    )
    _apply_profile(company, body)
    session.add(company)
    session.flush()
    return company


def update_company(
    session: Session,
    company: Company,
    body: CompanyIn,
    *,
    has_entries: bool,
    actor_user_id: int | None,
    info: RequestInfo | None,
) -> Company:
    _check_name_is_free(session, body.name, except_id=company.id)
    if body.base_currency != company.base_currency:
        if has_entries:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "This company has journal entries, so its currency cannot be changed",
            )
        company.base_currency = body.base_currency
    if not body.is_active and company.is_active:
        others = [c for c in list_companies(session) if c.is_active and c.id != company.id]
        if not others:
            raise HTTPException(
                status.HTTP_409_CONFLICT, "An organisation needs at least one active company"
            )
    before = company.name
    company.is_active = body.is_active
    company.require_second_person = body.require_second_person
    company.ai_enabled = body.ai_enabled
    _apply_profile(company, body)
    session.flush()
    record_audit(
        session,
        "company.updated",
        info=info,
        actor_user_id=actor_user_id,
        tenant_id=company.tenant_id,
        entity_type="company",
        entity_id=company.id,
        changes={"name": {"from": before, "to": company.name}} if before != company.name else None,
    )
    return company
