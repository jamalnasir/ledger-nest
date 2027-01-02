from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.audit.service import RequestInfo, RequestInfoDep
from app.ledger.common import Actor
from app.projects import service
from app.projects.schemas import InvoiceTimeIn, ProjectIn, ProjectOut, TimeEntryIn, TimeEntryOut
from app.sales.invoices import to_invoice_out
from app.sales.schemas import InvoiceOut
from app.tenancy.deps import TenantAccess, require_level
from app.tenancy.models import Level

router = APIRouter(prefix="/projects", tags=["projects"])

# Projects belong with sales: they are jobs done for customers.
ViewAccess = Annotated[TenantAccess, Depends(require_level("sales", Level.VIEW))]
ClerkAccess = Annotated[TenantAccess, Depends(require_level("sales", Level.DRAFT))]


def _actor(access: TenantAccess, info: RequestInfo) -> Actor:
    return Actor(
        tenant_id=access.tenant.id,
        company_id=access.company.id,
        user_id=access.user.id,
        info=info,
        post_limit=access.post_limit,
    )


@router.get("", response_model=list[ProjectOut])
def list_projects(access: ViewAccess) -> list[ProjectOut]:
    return service.list_projects(access.session)


@router.post("", response_model=ProjectOut, status_code=status.HTTP_201_CREATED)
def create_project(body: ProjectIn, access: ClerkAccess, info: RequestInfoDep) -> ProjectOut:
    project = service.create_project(access.session, _actor(access, info), body)
    access.session.commit()
    return service.projects_out(access.session, [project])[0]


@router.get("/{project_id}", response_model=ProjectOut)
def get_project(project_id: int, access: ViewAccess) -> ProjectOut:
    project = service.get_project(access.session, project_id)
    return service.projects_out(access.session, [project])[0]


@router.put("/{project_id}", response_model=ProjectOut)
def update_project(
    project_id: int, body: ProjectIn, access: ClerkAccess, info: RequestInfoDep
) -> ProjectOut:
    project = service.get_project(access.session, project_id, lock=True)
    service.update_project(access.session, _actor(access, info), project, body)
    access.session.commit()
    return service.projects_out(access.session, [project])[0]


@router.delete("/{project_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_project(project_id: int, access: ClerkAccess, info: RequestInfoDep) -> None:
    project = service.get_project(access.session, project_id, lock=True)
    service.delete_project(access.session, _actor(access, info), project)
    access.session.commit()


@router.get("/{project_id}/time", response_model=list[TimeEntryOut])
def list_time(project_id: int, access: ViewAccess) -> list[TimeEntryOut]:
    return service.list_time(access.session, service.get_project(access.session, project_id))


@router.post("/{project_id}/time", response_model=TimeEntryOut, status_code=status.HTTP_201_CREATED)
def add_time(
    project_id: int, body: TimeEntryIn, access: ClerkAccess, info: RequestInfoDep
) -> TimeEntryOut:
    project = service.get_project(access.session, project_id)
    entry = service.add_time(access.session, _actor(access, info), project, body)
    access.session.commit()
    return service.to_entry_out(access.session, entry)


@router.delete("/{project_id}/time/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_time(project_id: int, entry_id: int, access: ClerkAccess) -> None:
    service.delete_time(access.session, service.get_project(access.session, project_id), entry_id)
    access.session.commit()


@router.post(
    "/{project_id}/invoice-time", response_model=InvoiceOut, status_code=status.HTTP_201_CREATED
)
def invoice_time(
    project_id: int, body: InvoiceTimeIn, access: ClerkAccess, info: RequestInfoDep
) -> InvoiceOut:
    """Puts the project's unbilled time on a draft invoice to its customer."""
    project = service.get_project(access.session, project_id, lock=True)
    invoice = service.invoice_time(access.session, _actor(access, info), project, body)
    access.session.commit()
    return to_invoice_out(access.session, invoice)
