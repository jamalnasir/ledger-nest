"""Customers."""

from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.ledger.common import Actor, audit
from app.sales.models import (
    Customer,
    CustomerPayment,
    Invoice,
    InvoiceKind,
    InvoiceStatus,
    PaymentStatus,
)
from app.sales.schemas import CustomerIn, CustomerOut


def get_customer(session: Session, customer_id: int, *, lock: bool = False) -> Customer:
    statement = select(Customer).where(Customer.id == customer_id)
    if lock:
        statement = statement.with_for_update()
    customer = session.scalar(statement)
    if customer is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Customer not found")
    return customer


def balances(session: Session) -> dict[int, Decimal]:
    """What each customer owes: posted invoices, less credit notes and payments.

    It is negative when the customer has more credit than open invoices.
    """
    owed: dict[int, Decimal] = {}
    totals = session.execute(
        select(Invoice.customer_id, Invoice.kind, func.sum(Invoice.total))
        .where(Invoice.status == InvoiceStatus.POSTED)
        .group_by(Invoice.customer_id, Invoice.kind)
    )
    for customer_id, kind, amount in totals:
        sign = 1 if kind is InvoiceKind.INVOICE else -1
        owed[customer_id] = owed.get(customer_id, Decimal(0)) + sign * amount
    paid = session.execute(
        select(CustomerPayment.customer_id, func.sum(CustomerPayment.amount))
        .where(CustomerPayment.status == PaymentStatus.POSTED)
        .group_by(CustomerPayment.customer_id)
    )
    for customer_id, amount in paid:
        owed[customer_id] = owed.get(customer_id, Decimal(0)) - amount
    return owed


def to_customer_out(customer: Customer, balance: Decimal = Decimal(0)) -> CustomerOut:
    return CustomerOut(
        id=customer.id,
        name=customer.name,
        email=customer.email,
        phone=customer.phone,
        address=customer.address,
        tax_number=customer.tax_number,
        country=customer.country,
        payment_terms_days=customer.payment_terms_days,
        is_active=customer.is_active,
        balance=balance,
    )


def list_customers(session: Session) -> list[CustomerOut]:
    owed = balances(session)
    customers = session.scalars(select(Customer).order_by(Customer.name))
    return [to_customer_out(c, owed.get(c.id, Decimal(0))) for c in customers]


def _check_name_is_free(session: Session, name: str, *, except_id: int | None = None) -> None:
    existing = session.scalar(select(Customer.id).where(Customer.name == name))
    if existing is not None and existing != except_id:
        raise HTTPException(status.HTTP_409_CONFLICT, f"There is already a customer named {name}")


def _apply(customer: Customer, body: CustomerIn) -> None:
    customer.name = body.name
    customer.email = body.email or None
    customer.phone = body.phone or None
    customer.address = body.address or None
    customer.tax_number = body.tax_number or None
    customer.country = body.country or None
    customer.payment_terms_days = body.payment_terms_days
    customer.is_active = body.is_active


def create_customer(session: Session, actor: Actor, body: CustomerIn) -> Customer:
    _check_name_is_free(session, body.name)
    customer = Customer()
    _apply(customer, body)
    session.add(customer)
    session.flush()
    audit(session, actor, "customer.created", "customer", customer.id, {"name": customer.name})
    return customer


def update_customer(
    session: Session, actor: Actor, customer: Customer, body: CustomerIn
) -> Customer:
    _check_name_is_free(session, body.name, except_id=customer.id)
    before = {"name": customer.name, "is_active": customer.is_active}
    _apply(customer, body)
    after = {"name": customer.name, "is_active": customer.is_active}
    changes = {
        field: {"from": before[field], "to": after[field]}
        for field in before
        if before[field] != after[field]
    }
    audit(session, actor, "customer.updated", "customer", customer.id, changes or None)
    return customer


def delete_customer(session: Session, actor: Actor, customer: Customer) -> None:
    """Only a customer with no invoices can be deleted; others can be made inactive."""
    used = session.scalar(select(Invoice.id).where(Invoice.customer_id == customer.id).limit(1))
    if used is not None:
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "This customer has invoices. Make the customer inactive instead of deleting.",
        )
    audit(session, actor, "customer.deleted", "customer", customer.id, {"name": customer.name})
    session.delete(customer)
