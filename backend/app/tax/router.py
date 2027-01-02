from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends

from app.audit.service import RequestInfoDep
from app.core.db import utcnow
from app.ledger.common import Actor
from app.tax import report, service
from app.tax.schemas import PresetAppliedOut, PresetOut, TaxReportOut
from app.tenancy.deps import TenantAccess, require_level
from app.tenancy.models import Level

router = APIRouter(prefix="/tax", tags=["tax"])

# Reading the tax report goes with the reports; setting up rates goes with sales, where
# the tax rates are kept.
ReportsAccess = Annotated[TenantAccess, Depends(require_level("reports", Level.VIEW))]
SetupAccess = Annotated[TenantAccess, Depends(require_level("sales", Level.POST))]
AnyAccess = Annotated[TenantAccess, Depends(require_level("sales", Level.VIEW))]


@router.get("/presets", response_model=list[PresetOut])
def list_presets(access: AnyAccess) -> list[PresetOut]:
    """Starting points for a country's taxes. They are examples to check, not advice."""
    return service.list_presets()


@router.post("/presets/{country}/apply", response_model=PresetAppliedOut)
def apply_preset(country: str, access: SetupAccess, info: RequestInfoDep) -> PresetAppliedOut:
    """Adds a country's usual tax rates to the company. Rates it already has are kept."""
    actor = Actor(
        tenant_id=access.tenant.id,
        company_id=access.company.id,
        user_id=access.user.id,
        info=info,
        post_limit=access.post_limit,
    )
    applied = service.apply_preset(access.session, actor, country)
    access.session.commit()
    return applied


@router.get("/report", response_model=TaxReportOut)
def get_tax_report(
    access: ReportsAccess, date_from: date | None = None, date_to: date | None = None
) -> TaxReportOut:
    """Tax collected and paid between two dates (this calendar year so far if left out),
    for each tax rate.
    """
    today = utcnow().date()
    return report.tax_report(access.session, date_from or date(today.year, 1, 1), date_to or today)
