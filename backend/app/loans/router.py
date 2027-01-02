from typing import Annotated

from fastapi import APIRouter, Depends, status

from app.audit.service import RequestInfo, RequestInfoDep
from app.ledger.common import Actor
from app.loans import service
from app.loans.schemas import LoanIn, LoanOut, LoanPaymentIn, LoanSummaryOut, VoidIn
from app.tenancy.deps import TenantAccess, require_level
from app.tenancy.models import Level

router = APIRouter(prefix="/loans", tags=["loans"])

ViewAccess = Annotated[TenantAccess, Depends(require_level("ledger", Level.VIEW))]
# A loan and its instalments post to the ledger as they are recorded.
PostAccess = Annotated[TenantAccess, Depends(require_level("ledger", Level.POST))]


def _actor(access: TenantAccess, info: RequestInfo) -> Actor:
    return Actor(
        tenant_id=access.tenant.id,
        company_id=access.company.id,
        user_id=access.user.id,
        info=info,
        post_limit=access.post_limit,
    )


@router.get("", response_model=list[LoanSummaryOut])
def list_loans(access: ViewAccess) -> list[LoanSummaryOut]:
    return service.list_loans(access.session)


@router.post("", response_model=LoanOut, status_code=status.HTTP_201_CREATED)
def create_loan(body: LoanIn, access: PostAccess, info: RequestInfoDep) -> LoanOut:
    loan = service.create_loan(access.session, _actor(access, info), body)
    access.session.commit()
    return service.to_loan_out(access.session, loan)


@router.get("/{loan_id}", response_model=LoanOut)
def get_loan(loan_id: int, access: ViewAccess) -> LoanOut:
    return service.to_loan_out(access.session, service.get_loan(access.session, loan_id))


@router.post("/{loan_id}/delete", status_code=status.HTTP_204_NO_CONTENT)
def delete_loan(loan_id: int, body: VoidIn, access: PostAccess, info: RequestInfoDep) -> None:
    """Removes a loan nothing has been paid on. The date is for reversing its receipt."""
    loan = service.get_loan(access.session, loan_id, lock=True)
    service.delete_loan(access.session, _actor(access, info), loan, body.entry_date)
    access.session.commit()


@router.post("/{loan_id}/payments", response_model=LoanOut, status_code=status.HTTP_201_CREATED)
def pay_instalment(
    loan_id: int, body: LoanPaymentIn, access: PostAccess, info: RequestInfoDep
) -> LoanOut:
    loan = service.get_loan(access.session, loan_id, lock=True)
    service.pay_instalment(access.session, _actor(access, info), loan, body)
    access.session.commit()
    return service.to_loan_out(access.session, loan)


@router.post("/{loan_id}/payments/void-last", response_model=LoanOut)
def void_last_payment(
    loan_id: int, body: VoidIn, access: PostAccess, info: RequestInfoDep
) -> LoanOut:
    loan = service.get_loan(access.session, loan_id, lock=True)
    service.void_last_payment(access.session, _actor(access, info), loan, body.entry_date)
    access.session.commit()
    return service.to_loan_out(access.session, loan)
