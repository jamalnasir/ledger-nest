from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.assets import service
from app.assets.schemas import (
    AssetDetailOut,
    AssetIn,
    AssetOut,
    DisposeIn,
    RegisterOut,
    RunIn,
    RunOut,
    RunPreviewOut,
    RunSummaryOut,
    VoidIn,
)
from app.audit.service import RequestInfo, RequestInfoDep
from app.ledger.common import Actor
from app.tenancy.deps import TenantAccess, require_level
from app.tenancy.models import Level

router = APIRouter(prefix="/assets", tags=["fixed assets"])

# Fixed assets are part of the general ledger, and follow its levels.
ViewAccess = Annotated[TenantAccess, Depends(require_level("ledger", Level.VIEW))]
ClerkAccess = Annotated[TenantAccess, Depends(require_level("ledger", Level.DRAFT))]
PostAccess = Annotated[TenantAccess, Depends(require_level("ledger", Level.POST))]


def _actor(access: TenantAccess, info: RequestInfo) -> Actor:
    return Actor(
        tenant_id=access.tenant.id,
        company_id=access.company.id,
        user_id=access.user.id,
        info=info,
        post_limit=access.post_limit,
    )


@router.get("", response_model=RegisterOut)
def get_register(access: ViewAccess) -> RegisterOut:
    return service.register(access.session)


@router.post("", response_model=AssetOut, status_code=status.HTTP_201_CREATED)
def create_asset(body: AssetIn, access: ClerkAccess, info: RequestInfoDep) -> AssetOut:
    asset = service.create_asset(access.session, _actor(access, info), body)
    access.session.commit()
    return service.to_asset_out(access.session, asset)


@router.get("/depreciation", response_model=list[RunSummaryOut])
def list_runs(access: ViewAccess) -> list[RunSummaryOut]:
    return service.list_runs(access.session)


@router.get("/depreciation/preview", response_model=RunPreviewOut)
def preview_run(period_end: date, access: ViewAccess) -> RunPreviewOut:
    """What a run up to this month end would write off each asset."""
    return service.preview_run(access.session, period_end)


@router.post("/depreciation", response_model=RunOut, status_code=status.HTTP_201_CREATED)
def post_run(body: RunIn, access: PostAccess, info: RequestInfoDep) -> RunOut:
    run = service.post_run(access.session, _actor(access, info), body.period_end)
    access.session.commit()
    return service.to_run_out(access.session, run)


@router.get("/depreciation/{run_id}", response_model=RunOut)
def get_run(run_id: int, access: ViewAccess) -> RunOut:
    return service.to_run_out(access.session, service.get_run(access.session, run_id))


@router.post("/depreciation/{run_id}/void", response_model=RunOut)
def void_run(run_id: int, body: VoidIn, access: PostAccess, info: RequestInfoDep) -> RunOut:
    run = service.get_run(access.session, run_id, lock=True)
    service.void_run(access.session, _actor(access, info), run, body.entry_date)
    access.session.commit()
    return service.to_run_out(access.session, run)


@router.get("/{asset_id}", response_model=AssetDetailOut)
def get_asset(asset_id: int, access: ViewAccess) -> AssetDetailOut:
    return service.to_asset_detail(access.session, service.get_asset(access.session, asset_id))


@router.put("/{asset_id}", response_model=AssetOut)
def update_asset(
    asset_id: int, body: AssetIn, access: ClerkAccess, info: RequestInfoDep
) -> AssetOut:
    asset = service.get_asset(access.session, asset_id, lock=True)
    service.update_asset(access.session, _actor(access, info), asset, body)
    access.session.commit()
    return service.to_asset_out(access.session, asset)


@router.delete("/{asset_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_asset(asset_id: int, access: ClerkAccess, info: RequestInfoDep) -> None:
    asset = service.get_asset(access.session, asset_id, lock=True)
    service.delete_asset(access.session, _actor(access, info), asset)
    access.session.commit()


@router.post("/{asset_id}/dispose", response_model=AssetOut)
def dispose(asset_id: int, body: DisposeIn, access: PostAccess, info: RequestInfoDep) -> AssetOut:
    asset = service.get_asset(access.session, asset_id, lock=True)
    service.dispose(access.session, _actor(access, info), asset, body)
    access.session.commit()
    return service.to_asset_out(access.session, asset)


@router.post("/{asset_id}/undo-disposal", response_model=AssetOut)
def undo_disposal(
    asset_id: int, body: VoidIn, access: PostAccess, info: RequestInfoDep
) -> AssetOut:
    asset = service.get_asset(access.session, asset_id, lock=True)
    service.undo_disposal(access.session, _actor(access, info), asset, body.entry_date)
    access.session.commit()
    return service.to_asset_out(access.session, asset)
