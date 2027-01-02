from datetime import date
from decimal import Decimal
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response, status
from sqlalchemy.exc import IntegrityError

from app.audit.service import RequestInfo, RequestInfoDep
from app.core.db import utcnow
from app.ledger.common import Actor
from app.purchases import bills, payments, reports, settings, vendors
from app.purchases.models import BillKind, BillStatus
from app.purchases.schemas import (
    AgedPayablesOut,
    ApplyIn,
    BillCreateIn,
    BillIn,
    BillOut,
    BillPageOut,
    BillSummaryOut,
    PaymentIn,
    PaymentOut,
    PaymentPageOut,
    PurchaseSettingsIn,
    PurchaseSettingsOut,
    UnapplyIn,
    VendorIn,
    VendorOut,
    VoidIn,
)
from app.tenancy.deps import TenantAccess, require_level
from app.tenancy.models import Level

router = APIRouter(prefix="/purchases", tags=["purchases"])

# What a member needs in this module: to read, to prepare records, to post, to administer.
TenantAccessDep = Annotated[TenantAccess, Depends(require_level("purchases", Level.VIEW))]
ClerkAccess = Annotated[TenantAccess, Depends(require_level("purchases", Level.DRAFT))]
AccountantAccess = Annotated[TenantAccess, Depends(require_level("purchases", Level.POST))]
AdminAccess = Annotated[TenantAccess, Depends(require_level("purchases", Level.ADMIN))]

Limit = Annotated[int, Query(ge=1, le=200)]
Offset = Annotated[int, Query(ge=0)]


def _actor(access: TenantAccess, info: RequestInfo) -> Actor:
    return Actor(
        tenant_id=access.tenant.id,
        company_id=access.company.id,
        user_id=access.user.id,
        info=info,
        post_limit=access.post_limit,
    )


# --- Vendors -----------------------------------------------------------------------


@router.get("/vendors", response_model=list[VendorOut])
def list_vendors(access: TenantAccessDep) -> list[VendorOut]:
    return vendors.list_vendors(access.session)


@router.post("/vendors", response_model=VendorOut, status_code=status.HTTP_201_CREATED)
def create_vendor(body: VendorIn, access: ClerkAccess, info: RequestInfoDep) -> VendorOut:
    vendor = vendors.create_vendor(access.session, _actor(access, info), body)
    access.session.commit()
    return vendors.to_vendor_out(vendor)


@router.put("/vendors/{vendor_id}", response_model=VendorOut)
def update_vendor(
    vendor_id: int, body: VendorIn, access: ClerkAccess, info: RequestInfoDep
) -> VendorOut:
    vendor = vendors.get_vendor(access.session, vendor_id, lock=True)
    vendors.update_vendor(access.session, _actor(access, info), vendor, body)
    access.session.commit()
    owed = vendors.balances(access.session).get(vendor.id)
    return vendors.to_vendor_out(vendor, owed or Decimal(0))


@router.delete("/vendors/{vendor_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_vendor(vendor_id: int, access: ClerkAccess, info: RequestInfoDep) -> None:
    vendor = vendors.get_vendor(access.session, vendor_id, lock=True)
    vendors.delete_vendor(access.session, _actor(access, info), vendor)
    access.session.commit()


@router.get("/vendors/{vendor_id}/open-bills", response_model=list[BillSummaryOut])
def list_open_bills(vendor_id: int, access: TenantAccessDep) -> list[BillSummaryOut]:
    """The vendor's posted bills that still have something to pay."""
    vendors.get_vendor(access.session, vendor_id)
    return bills.open_bills(access.session, vendor_id)


# --- Settings -----------------------------------------------------------------------


@router.get("/settings", response_model=PurchaseSettingsOut)
def get_settings(access: TenantAccessDep) -> PurchaseSettingsOut:
    account = settings.find_payable_account(access.session)
    return PurchaseSettingsOut(payable_account_id=None if account is None else account.id)


@router.put("/settings", response_model=PurchaseSettingsOut)
def update_settings(
    body: PurchaseSettingsIn, access: AccountantAccess, info: RequestInfoDep
) -> PurchaseSettingsOut:
    """Chooses the account new bills are posted to. Posted bills keep theirs."""
    account = settings.set_payable_account(
        access.session, _actor(access, info), body.payable_account_id
    )
    access.session.commit()
    return PurchaseSettingsOut(payable_account_id=account.id)


# --- Bills ------------------------------------------------------------------------


def _require_accountant(access: TenantAccess) -> None:
    if access.level("purchases") < Level.POST:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Your role does not let you post")


@router.get("/bills", response_model=BillPageOut)
def list_bills(
    access: TenantAccessDep,
    kind: BillKind | None = None,
    bill_status: Annotated[BillStatus | None, Query(alias="status")] = None,
    vendor_id: int | None = None,
    limit: Limit = 50,
    offset: Offset = 0,
) -> BillPageOut:
    """Bills and vendor credits; `kind` shows only one of the two."""
    items, total = bills.list_bills(
        access.session,
        kind=kind,
        bill_status=bill_status,
        vendor_id=vendor_id,
        limit=limit,
        offset=offset,
    )
    return BillPageOut(items=items, total=total)


@router.post("/bills", response_model=BillOut, status_code=status.HTTP_201_CREATED)
def create_bill(body: BillCreateIn, access: ClerkAccess, info: RequestInfoDep) -> BillOut:
    """Creates a draft bill or vendor credit, or with `post: true` a posted one."""
    if body.post:
        _require_accountant(access)
    actor = _actor(access, info)
    bill = bills.create_draft(access.session, actor, body)
    if body.post:
        bills.post_bill(access.session, actor, bill)
    access.session.commit()
    return bills.to_bill_out(access.session, bill)


@router.get("/bills/{bill_id}", response_model=BillOut)
def get_bill(bill_id: int, access: TenantAccessDep) -> BillOut:
    return bills.to_bill_out(access.session, bills.get_bill(access.session, bill_id))


@router.put("/bills/{bill_id}", response_model=BillOut)
def update_bill(bill_id: int, body: BillIn, access: ClerkAccess, info: RequestInfoDep) -> BillOut:
    """Replaces a draft. Posted bills cannot be changed."""
    bill = bills.get_bill(access.session, bill_id, lock=True)
    bills.update_draft(access.session, _actor(access, info), bill, body)
    access.session.commit()
    return bills.to_bill_out(access.session, bill)


@router.delete("/bills/{bill_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_bill(bill_id: int, access: ClerkAccess) -> None:
    """Deletes a draft. Posted bills cannot be deleted."""
    bill = bills.get_bill(access.session, bill_id, lock=True)
    bills.delete_draft(access.session, bill)
    access.session.commit()


@router.post("/bills/{bill_id}/post", response_model=BillOut)
def post_bill(bill_id: int, access: AccountantAccess, info: RequestInfoDep) -> BillOut:
    bill = bills.get_bill(access.session, bill_id, lock=True)
    bills.post_bill(access.session, _actor(access, info), bill)
    access.session.commit()
    return bills.to_bill_out(access.session, bill)


@router.post("/bills/{bill_id}/void", response_model=BillOut)
def void_bill(
    bill_id: int, body: VoidIn, access: AccountantAccess, info: RequestInfoDep
) -> BillOut:
    """Cancels a posted, unpaid bill by reversing its journal entry."""
    bill = bills.get_bill(access.session, bill_id, lock=True)
    bills.void_bill(access.session, _actor(access, info), bill, body.entry_date)
    access.session.commit()
    return bills.to_bill_out(access.session, bill)


def _wanted(body: ApplyIn) -> dict[int, Decimal]:
    return {allocation.bill_id: allocation.amount for allocation in body.allocations}


@router.post("/bills/{bill_id}/apply", response_model=BillOut)
def apply_vendor_credit(
    bill_id: int, body: ApplyIn, access: AccountantAccess, info: RequestInfoDep
) -> BillOut:
    """Puts a posted vendor credit against the vendor's bills."""
    vendor_credit = bills.get_bill(access.session, bill_id, lock=True)
    bills.apply_credit(
        access.session, _actor(access, info), vendor_credit, _wanted(body), utcnow().date()
    )
    access.session.commit()
    return bills.to_bill_out(access.session, vendor_credit)


@router.post("/bills/{bill_id}/unapply", response_model=BillOut)
def unapply_vendor_credit(
    bill_id: int, body: UnapplyIn, access: AccountantAccess, info: RequestInfoDep
) -> BillOut:
    """Takes a vendor credit off one bill."""
    vendor_credit = bills.get_bill(access.session, bill_id, lock=True)
    bills.unapply_credit(access.session, _actor(access, info), vendor_credit, body.bill_id)
    access.session.commit()
    return bills.to_bill_out(access.session, vendor_credit)


# --- Payments made -------------------------------------------------------------------


@router.get("/payments", response_model=PaymentPageOut)
def list_payments(
    access: TenantAccessDep, vendor_id: int | None = None, limit: Limit = 50, offset: Offset = 0
) -> PaymentPageOut:
    items, total = payments.list_payments(
        access.session, vendor_id=vendor_id, limit=limit, offset=offset
    )
    return PaymentPageOut(items=items, total=total)


@router.post("/payments", response_model=PaymentOut, status_code=status.HTTP_201_CREATED)
def record_payment(
    body: PaymentIn,
    access: AccountantAccess,
    info: RequestInfoDep,
    response: Response,
    idempotency_key: Annotated[str | None, Header(min_length=1, max_length=100)] = None,
) -> PaymentOut:
    """Records a payment and posts it to the ledger.

    Send an `Idempotency-Key` header to make a retry safe: a second request with the same
    key returns the payment the first one recorded (status 200) instead of another.
    """
    session = access.session
    body_hash = payments.request_hash(body)

    def replay() -> PaymentOut | None:
        if idempotency_key is None:
            return None
        existing = payments.find_by_idempotency_key(session, idempotency_key)
        if existing is None:
            return None
        if existing.idempotency_hash != body_hash:
            raise HTTPException(
                status.HTTP_422_UNPROCESSABLE_CONTENT,
                "This Idempotency-Key was already used for a different request",
            )
        response.status_code = status.HTTP_200_OK
        return payments.to_payment_out(session, existing)

    if (earlier := replay()) is not None:
        return earlier
    try:
        payment = payments.record_payment(
            session,
            _actor(access, info),
            body,
            idempotency_key=idempotency_key,
            idempotency_hash=body_hash,
        )
        session.commit()
    except IntegrityError:
        # Two requests with the same key arrived together and the other one won.
        session.rollback()
        if (earlier := replay()) is not None:
            return earlier
        raise
    return payments.to_payment_out(session, payment)


@router.get("/payments/{payment_id}", response_model=PaymentOut)
def get_payment(payment_id: int, access: TenantAccessDep) -> PaymentOut:
    return payments.to_payment_out(access.session, payments.get_payment(access.session, payment_id))


@router.post("/payments/{payment_id}/apply", response_model=PaymentOut)
def apply_payment(
    payment_id: int, body: ApplyIn, access: AccountantAccess, info: RequestInfoDep
) -> PaymentOut:
    """Puts money left on a payment against the vendor's bills."""
    payment = payments.get_payment(access.session, payment_id, lock=True)
    payments.apply_payment(
        access.session, _actor(access, info), payment, _wanted(body), utcnow().date()
    )
    access.session.commit()
    return payments.to_payment_out(access.session, payment)


@router.post("/payments/{payment_id}/unapply", response_model=PaymentOut)
def unapply_payment(
    payment_id: int, body: UnapplyIn, access: AccountantAccess, info: RequestInfoDep
) -> PaymentOut:
    """Takes a payment off one bill; the money stays with the vendor as credit."""
    payment = payments.get_payment(access.session, payment_id, lock=True)
    payments.unapply_payment(access.session, _actor(access, info), payment, body.bill_id)
    access.session.commit()
    return payments.to_payment_out(access.session, payment)


@router.post("/payments/{payment_id}/void", response_model=PaymentOut)
def void_payment(
    payment_id: int, body: VoidIn, access: AccountantAccess, info: RequestInfoDep
) -> PaymentOut:
    """Cancels a payment by reversing its journal entry."""
    payment = payments.get_payment(access.session, payment_id, lock=True)
    payments.void_payment(access.session, _actor(access, info), payment, body.entry_date)
    access.session.commit()
    return payments.to_payment_out(access.session, payment)


# --- Reports -------------------------------------------------------------------------


@router.get("/aged-payables", response_model=AgedPayablesOut)
def get_aged_payables(access: TenantAccessDep, as_of: date | None = None) -> AgedPayablesOut:
    """What is owed to vendors on `as_of` (today if left out), by how overdue it is."""
    return reports.aged_payables(access.session, as_of or utcnow().date())
