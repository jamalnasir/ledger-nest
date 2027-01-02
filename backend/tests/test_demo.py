import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, func, select
from sqlalchemy.orm import Session

from app.auth.models import User
from app.banking.models import BankAccount
from app.core.config import get_settings
from app.demo import DEMO_ACCOUNTS, DEMO_PASSWORD, sync_demo_data
from app.ledger.defaults import DEFAULT_ACCOUNTS
from app.ledger.models import Account, JournalEntry
from app.purchases.models import Bill, VendorPayment
from app.sales.models import CustomerPayment, Invoice
from app.tenancy.context import tenant_context
from app.tenancy.models import Membership, Tenant


@pytest.fixture
def demo_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(get_settings(), "demo_mode", True)


def _login(client: TestClient, email: str) -> int:
    response = client.post("/api/v1/auth/login", json={"email": email, "password": DEMO_PASSWORD})
    return response.status_code


def test_demo_accounts_are_hidden_and_absent_by_default(client: TestClient, engine: Engine) -> None:
    with Session(engine) as session:
        sync_demo_data(session)
        assert session.scalar(select(func.count(User.id))) == 0
    assert client.get("/api/v1/auth/demo-accounts").json() == []
    assert _login(client, DEMO_ACCOUNTS[0][1]) == 401


@pytest.mark.usefixtures("demo_mode")
def test_demo_mode_seeds_one_account_per_role(client: TestClient, engine: Engine) -> None:
    with Session(engine) as session:
        sync_demo_data(session)
        sync_demo_data(session)  # running it again changes nothing
        assert session.scalar(select(func.count(User.id))) == 5
        assert session.scalar(select(func.count(Tenant.id))) == 1
        assert session.scalar(select(func.count(Membership.id))) == 5
        # The demo organisation also gets a ledger with a few posted entries, once.
        tenant_id = session.scalars(select(Tenant.id)).one()
        with tenant_context(tenant_id):
            assert session.scalar(select(func.count(Account.id))) == len(DEFAULT_ACCOUNTS)
            posted = session.scalars(select(JournalEntry.number).order_by(JournalEntry.number))
            assert list(posted) == [1, 2, 3, 4, 5, 6, 7, 8, 9]
            # Two sample invoices, the first of them paid.
            invoices = session.execute(select(Invoice.number, Invoice.total).order_by(Invoice.id))
            assert [(number, int(total)) for number, total in invoices] == [(1, 7500), (2, 5250)]
            assert session.scalars(select(CustomerPayment.amount)).one() == 7500
            # Two sample bills, the first of them paid.
            bills = session.execute(select(Bill.number, Bill.total).order_by(Bill.id))
            assert [(number, int(total)) for number, total in bills] == [(1, 2500), (2, 320)]
            assert session.scalars(select(VendorPayment.amount)).one() == 2500
            assert session.scalars(select(BankAccount.name)).one() == "Main bank account"

    listed = client.get("/api/v1/auth/demo-accounts").json()
    assert [a["role"] for a in listed] == ["owner", "admin", "accountant", "clerk", "viewer"]

    for account in listed:
        login = client.post(
            "/api/v1/auth/login", json={"email": account["email"], "password": account["password"]}
        )
        assert login.status_code == 200
        me = client.get(
            "/api/v1/auth/me", headers={"Authorization": f"Bearer {login.json()['access_token']}"}
        ).json()
        assert [(o["name"], o["role"]) for o in me["organisations"]] == [
            ("Demo Trading Co", account["role"])
        ]


def test_leaving_demo_mode_locks_the_demo_accounts(
    client: TestClient, engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    settings = get_settings()
    monkeypatch.setattr(settings, "demo_mode", True)
    with Session(engine) as session:
        sync_demo_data(session)
    assert _login(client, "owner@demo.example.com") == 200

    monkeypatch.setattr(settings, "demo_mode", False)
    with Session(engine) as session:
        sync_demo_data(session)
    assert _login(client, "owner@demo.example.com") == 401
    assert client.post("/api/v1/auth/refresh").status_code == 401
    assert client.get("/api/v1/auth/demo-accounts").json() == []
