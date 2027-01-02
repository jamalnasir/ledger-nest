"""Demo accounts: one organisation with a user for each role.

Run `python -m app.demo` after migrations. It follows the DEMO_MODE setting:

* on: the demo organisation and accounts are created (or re-enabled);
* off: any demo accounts that exist are deactivated and signed out, so a published
  password never works on an installation that has left demo mode.
"""

from datetime import date
from decimal import Decimal

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.audit.service import record_audit
from app.auth.models import RefreshToken, User
from app.auth.security import hash_password
from app.banking import accounts as bank_accounts
from app.banking.schemas import BankAccountIn
from app.core.config import get_settings
from app.core.db import SessionFactory, get_engine, utcnow
from app.ledger import journals
from app.ledger.common import Actor
from app.ledger.models import Account, JournalEntry
from app.ledger.schemas import JournalEntryIn, JournalLineIn
from app.ledger.setup import set_up_ledger
from app.purchases import bills, vendors
from app.purchases import payments as vendor_payments
from app.purchases.schemas import AllocationIn as BillAllocationIn
from app.purchases.schemas import BillIn, BillLineIn, VendorIn
from app.purchases.schemas import PaymentIn as VendorPaymentIn
from app.sales import customers, invoices, payments, settings
from app.sales.schemas import (
    AllocationIn,
    CustomerIn,
    InvoiceIn,
    InvoiceLineIn,
    PaymentIn,
    TaxRateIn,
)
from app.tenancy.context import tenant_context
from app.tenancy.models import Company, Membership, Role, Tenant
from app.tenancy.schemas import CompanyIn
from app.tenancy.service import create_company

DEMO_ORGANISATION = "Demo Trading Co"
DEMO_SLUG = "demo-trading-co"
# Public on purpose: it is shown on the sign-in page when demo mode is on.
DEMO_PASSWORD = "ledgernest-demo"  # noqa: S105
DEMO_ACCOUNTS: list[tuple[Role, str, str]] = [
    (Role.OWNER, "owner@demo.example.com", "Olivia Owner"),
    (Role.ADMIN, "admin@demo.example.com", "Adam Admin"),
    (Role.ACCOUNTANT, "accountant@demo.example.com", "Amira Accountant"),
    (Role.CLERK, "clerk@demo.example.com", "Chen Clerk"),
    (Role.VIEWER, "viewer@demo.example.com", "Vera Viewer"),
]
DEMO_EMAILS = [email for _, email, _ in DEMO_ACCOUNTS]

# Sample entries: (day of January, description, account debited, account credited, amount).
DEMO_ENTRIES: list[tuple[int, str, str, str, str]] = [
    (2, "Owner's investment", "1010", "3000", "50000"),
    (5, "Office equipment", "1500", "1010", "8400"),
    (28, "Salaries for January", "6000", "1010", "6200"),
]
# Sample invoices: (day of January, customer, what was sold, amount, paid in full?).
DEMO_INVOICES: list[tuple[int, str, str, str, bool]] = [
    (12, "Northwind Traders", "Website redesign", "7500", True),
    (15, "Contoso Ltd", "Consulting, January", "5250", False),
]


def _add_sample_sales(
    session: Session, actor: Actor, accounts: dict[str, int], today: date
) -> None:
    """Two customers with an invoice each, one of them paid, and a tax rate to try out."""
    settings.create_tax_rate(
        session,
        actor,
        TaxRateIn(name="Sales tax 10%", rate=Decimal(10), account_id=accounts["2100"]),
    )
    for day, name, sold, amount, paid in DEMO_INVOICES:
        customer = customers.create_customer(session, actor, CustomerIn(name=name))
        on = min(date(today.year, 1, day), today)
        invoice = invoices.create_draft(
            session,
            actor,
            InvoiceIn(
                customer_id=customer.id,
                invoice_date=on,
                lines=[
                    InvoiceLineIn(
                        description=sold, unit_price=Decimal(amount), account_id=accounts["4000"]
                    )
                ],
            ),
        )
        invoices.post_invoice(session, actor, invoice)
        if paid:
            payments.record_payment(
                session,
                actor,
                PaymentIn(
                    customer_id=customer.id,
                    payment_date=on,
                    amount=invoice.total,
                    deposit_account_id=accounts["1010"],
                    allocations=[AllocationIn(invoice_id=invoice.id, amount=invoice.total)],
                ),
            )


# Sample bills: (day of January, vendor, what was bought, expense account, amount, paid?).
DEMO_BILLS: list[tuple[int, str, str, str, str, bool]] = [
    (10, "City Properties", "Office rent for January", "6100", "2500", True),
    (22, "Paper & Co", "Office supplies", "6300", "320", False),
]


def _add_sample_purchases(
    session: Session, actor: Actor, accounts: dict[str, int], today: date
) -> None:
    """Two vendors with a bill each, one of them paid."""
    for day, name, bought, account_code, amount, paid in DEMO_BILLS:
        vendor = vendors.create_vendor(session, actor, VendorIn(name=name))
        on = min(date(today.year, 1, day), today)
        bill = bills.create_draft(
            session,
            actor,
            BillIn(
                vendor_id=vendor.id,
                bill_date=on,
                lines=[
                    BillLineIn(
                        description=bought,
                        unit_price=Decimal(amount),
                        account_id=accounts[account_code],
                    )
                ],
            ),
        )
        bills.post_bill(session, actor, bill)
        if paid:
            vendor_payments.record_payment(
                session,
                actor,
                VendorPaymentIn(
                    vendor_id=vendor.id,
                    payment_date=on,
                    amount=bill.total,
                    payment_account_id=accounts["1010"],
                    allocations=[BillAllocationIn(bill_id=bill.id, amount=bill.total)],
                ),
            )


def _add_sample_entries(session: Session, actor: Actor) -> None:
    """Posts sample entries, invoices and bills. Skipped once any entry exists."""
    with tenant_context(actor.tenant_id):
        if session.scalar(select(func.count(JournalEntry.id))):
            return
        accounts = {a.code: a.id for a in session.scalars(select(Account))}
        today = utcnow().date()
        try:
            with session.begin_nested():
                for day, description, debit_code, credit_code, amount in DEMO_ENTRIES:
                    body = JournalEntryIn(
                        # Never dated in the future, so the entries show up straight away.
                        entry_date=min(date(today.year, 1, day), today),
                        description=description,
                        lines=[
                            JournalLineIn(account_id=accounts[debit_code], debit=Decimal(amount)),
                            JournalLineIn(account_id=accounts[credit_code], credit=Decimal(amount)),
                        ],
                    )
                    journals.post_entry(session, actor, journals.create_draft(session, actor, body))
                _add_sample_sales(session, actor, accounts, today)
                _add_sample_purchases(session, actor, accounts, today)
                # A bank account, so the dashboard and the cash flow statement have cash.
                bank_accounts.create_bank_account(
                    session,
                    actor,
                    BankAccountIn(name="Main bank account", account_id=accounts["1010"]),
                )
        except (HTTPException, KeyError):
            # The demo chart or periods were changed by hand; leave the ledger as it is.
            return


def sync_demo_data(session: Session) -> str:
    """Brings the demo accounts in line with DEMO_MODE. Safe to run on every start."""
    users = {u.email: u for u in session.scalars(select(User).where(User.email.in_(DEMO_EMAILS)))}

    if not get_settings().demo_mode:
        for user in users.values():
            user.is_active = False
        if users:
            session.execute(
                update(RefreshToken)
                .where(
                    RefreshToken.user_id.in_([u.id for u in users.values()]),
                    RefreshToken.revoked_at.is_(None),
                )
                .values(revoked_at=utcnow())
            )
        session.commit()
        return f"Demo mode is off ({len(users)} demo accounts deactivated)."

    tenant = session.scalar(select(Tenant).where(Tenant.slug == DEMO_SLUG))
    if tenant is None:
        tenant = Tenant(name=DEMO_ORGANISATION, slug=DEMO_SLUG, base_currency="USD")
        session.add(tenant)
        session.flush()
        record_audit(
            session,
            "organisation.created",
            tenant_id=tenant.id,
            entity_type="organisation",
            entity_id=tenant.id,
            changes={"name": DEMO_ORGANISATION, "base_currency": "USD", "demo": True},
        )

    for role, email, full_name in DEMO_ACCOUNTS:
        account = users.get(email)
        if account is None:
            account = User(
                email=email, password_hash=hash_password(DEMO_PASSWORD), full_name=full_name
            )
            session.add(account)
            session.flush()
        account.is_active = True
        # Demo addresses receive no mail, so there is nothing to confirm.
        if account.email_verified_at is None:
            account.email_verified_at = utcnow()
        membership = session.scalar(
            select(Membership).where(
                Membership.tenant_id == tenant.id, Membership.user_id == account.id
            )
        )
        if membership is None:
            session.add(Membership(tenant_id=tenant.id, user_id=account.id, role=role))
        else:
            membership.role = role

    # An organisation made before companies existed gets its first company here.
    with tenant_context(tenant.id):
        has_company = session.scalar(select(func.count(Company.id)))
    if not has_company:
        create_company(
            session, tenant, CompanyIn(name=DEMO_ORGANISATION, base_currency="USD"), None, None
        )
    actor = Actor(tenant_id=tenant.id)
    set_up_ledger(session, actor)
    _add_sample_entries(session, actor)
    session.commit()
    return f"Demo mode is on: {len(DEMO_ACCOUNTS)} demo accounts are ready."


def main() -> None:
    with SessionFactory(bind=get_engine()) as session:
        print(sync_demo_data(session))  # noqa: T201


if __name__ == "__main__":
    main()
