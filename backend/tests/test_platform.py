"""Plans, limits, trials and the platform admin area."""

from datetime import timedelta
from typing import Any

from fastapi.testclient import TestClient
from sqlalchemy import Engine, select

from app.auth.models import User
from app.core.db import SessionFactory, utcnow
from app.platform import cli
from tests.helpers import Account, register
from tests.test_ledger import ENTRIES, TODAY, _body, _codes, _member

PLATFORM = "/api/v1/platform"
PLAN = "/api/v1/organisations/current/plan"
COMPANIES = "/api/v1/organisations/current/companies"
MEMBERS = "/api/v1/organisations/current/members"
INVITATIONS = "/api/v1/organisations/current/invitations"
ROLES = "/api/v1/organisations/current/roles"


def _operator(client: TestClient, engine: Engine) -> Account:
    """Someone who runs the service: named from the command line, never from the app."""
    operator = register(client, "ops@example.com", "Operations")
    assert cli.main(["grant", "OPS@example.com"], engine) == 0
    return operator


def _plan(client: TestClient, operator: Account, code: str, **body: Any) -> dict[str, Any]:
    response = client.post(
        f"{PLATFORM}/plans",
        json={"code": code, "name": code.title(), **body},
        headers=operator.bearer,
    )
    assert response.status_code == 201, response.text
    return dict(response.json())


def _put_on(client: TestClient, operator: Account, ada: Account, **body: Any) -> dict[str, Any]:
    response = client.patch(
        f"{PLATFORM}/organisations/{ada.organisation_id}", json=body, headers=operator.bearer
    )
    assert response.status_code == 200, response.text
    return dict(response.json())


def test_a_new_organisation_has_no_limits(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    plan = client.get(PLAN, headers=ada.headers).json()
    assert (plan["plan"]["code"], plan["status"], plan["read_only"]) == (
        "standard",
        "active",
        False,
    )
    assert plan["plan"]["max_companies"] is None
    assert plan["features"] == ["ai", "custom_roles", "e_invoicing"]
    assert plan["usage"] == {
        "companies": 1,
        "members": 1,
        "documents_this_month": 0,
        "ai_calls_this_month": 0,
    }


def test_the_platform_area_is_hidden_from_everyone_else(client: TestClient, engine: Engine) -> None:
    ada = register(client, "ada@example.com")
    for path in ("summary", "plans", "organisations"):
        assert client.get(f"{PLATFORM}/{path}", headers=ada.bearer).status_code == 404
    assert (
        client.patch(
            f"{PLATFORM}/organisations/{ada.organisation_id}",
            json={"is_active": False},
            headers=ada.bearer,
        ).status_code
        == 404
    )
    assert (
        client.get("/api/v1/auth/me", headers=ada.bearer).json()["user"]["is_platform_admin"]
        is False
    )

    operator = _operator(client, engine)
    assert (
        client.get("/api/v1/auth/me", headers=operator.bearer).json()["user"]["is_platform_admin"]
        is True
    )
    assert cli.main(["grant", "nobody@example.com"], engine) == 1
    assert cli.main(["revoke", "ops@example.com"], engine) == 0
    assert client.get(f"{PLATFORM}/summary", headers=operator.bearer).status_code == 404


def test_a_plan_limits_companies_members_documents_and_features(
    client: TestClient, engine: Engine
) -> None:
    operator = _operator(client, engine)
    ada = register(client, "ada@example.com")
    register(client, "bob@example.com", "Bob Co")
    register(client, "cy@example.com", "Cy Co")
    codes = _codes(client, ada)
    _plan(
        client,
        operator,
        "starter",
        price_note="Free",
        max_companies=1,
        max_members=2,
        max_documents_per_month=1,
        features=[],
    )
    assert (
        client.post(
            f"{PLATFORM}/plans", json={"code": "starter", "name": "Again"}, headers=operator.bearer
        ).status_code
        == 409
    )
    assert (
        client.post(
            f"{PLATFORM}/plans",
            json={"code": "x", "name": "X", "features": ["teleport"]},
            headers=operator.bearer,
        ).status_code
        == 422
    )

    changed = _put_on(client, operator, ada, plan_code="starter")
    assert (changed["plan_code"], changed["usage"]["companies"]) == ("starter", 1)
    # The organisation's own admins can see what the operator changed.
    audit = client.get("/api/v1/organisations/current/audit-log", headers=ada.headers).json()
    assert audit["items"][0]["action"] == "platform.organisation_changed"

    # One company only.
    more = client.post(
        COMPANIES, json={"name": "Second", "base_currency": "EUR"}, headers=ada.headers
    )
    assert more.status_code == 402
    assert "1 companies" in more.json()["detail"]
    # Two members, counting an invitation that is still open.
    assert (
        client.post(
            INVITATIONS, json={"email": "new@example.com", "role": "clerk"}, headers=ada.headers
        ).status_code
        == 201
    )
    assert (
        client.post(
            MEMBERS, json={"email": "bob@example.com", "role": "clerk"}, headers=ada.headers
        ).status_code
        == 402
    )
    assert (
        client.post(
            INVITATIONS, json={"email": "cy@example.com", "role": "clerk"}, headers=ada.headers
        ).status_code
        == 402
    )
    # No roles of its own, no electronic invoices, no AI on this plan.
    assert (
        client.post(
            ROLES, json={"name": "Desk", "permissions": {}}, headers=ada.headers
        ).status_code
        == 402
    )

    customer = client.post(
        "/api/v1/sales/customers", json={"name": "Globex"}, headers=ada.headers
    ).json()
    invoice_body = {
        "customer_id": customer["id"],
        "invoice_date": str(TODAY),
        "post": True,
        "lines": [{"description": "Work", "unit_price": "10", "account_id": codes["4000"]}],
    }
    first = client.post("/api/v1/sales/invoices", json=invoice_body, headers=ada.headers)
    assert first.status_code == 201, first.text
    assert (
        client.get(
            f"/api/v1/sales/invoices/{first.json()['id']}/ubl", headers=ada.headers
        ).status_code
        == 402
    )
    # One posted document a month. A draft can still be prepared; journal entries are not counted.
    second = client.post("/api/v1/sales/invoices", json=invoice_body, headers=ada.headers)
    assert second.status_code == 402
    assert (
        client.post(
            "/api/v1/sales/invoices", json={**invoice_body, "post": False}, headers=ada.headers
        ).status_code
        == 201
    )
    assert (
        client.post(ENTRIES, json=_body(codes, post=True), headers=ada.headers).status_code == 201
    )
    assert client.get(PLAN, headers=ada.headers).json()["usage"]["documents_this_month"] == 1

    # A feature can be switched on for one organisation.
    _put_on(client, operator, ada, feature_overrides={"custom_roles": True})
    assert (
        client.post(
            ROLES, json={"name": "Desk", "permissions": {}}, headers=ada.headers
        ).status_code
        == 201
    )
    assert client.get(PLAN, headers=ada.headers).json()["features"] == ["custom_roles"]
    # Others are not touched by any of this.
    bob = Account(
        "bob@example.com",
        client.post(
            "/api/v1/auth/login",
            json={"email": "bob@example.com", "password": "a long test passphrase"},
        ).json()["access_token"],
        0,
    )
    organisations = client.get("/api/v1/organisations", headers=bob.bearer).json()
    assert (
        client.post(
            ROLES,
            json={"name": "Desk", "permissions": {}},
            headers={**bob.bearer, "X-Organisation-Id": str(organisations[0]["id"])},
        ).status_code
        == 201
    )


def test_a_trial_that_ran_out_makes_the_books_read_only(client: TestClient, engine: Engine) -> None:
    operator = _operator(client, engine)
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)
    assert (
        client.post(ENTRIES, json=_body(codes, post=True), headers=ada.headers).status_code == 201
    )

    tomorrow = (utcnow() + timedelta(days=1)).isoformat()
    state = _put_on(client, operator, ada, status="trialing", trial_ends_at=tomorrow)
    assert (state["status"], state["read_only"]) == ("trialing", False)
    assert client.post(ENTRIES, json=_body(codes), headers=ada.headers).status_code == 201

    yesterday = (utcnow() - timedelta(days=1)).isoformat()
    assert _put_on(client, operator, ada, trial_ends_at=yesterday)["read_only"] is True
    refused = client.post(ENTRIES, json=_body(codes), headers=ada.headers)
    assert refused.status_code == 402
    assert "can still be read" in refused.json()["detail"]
    # Reading and exporting still work.
    assert client.get(ENTRIES, headers=ada.headers).json()["total"] == 2
    assert client.get("/api/v1/ledger/trial-balance", headers=ada.headers).status_code == 200
    assert client.get(PLAN, headers=ada.headers).json()["read_only"] is True

    # Made active again, it works as before.
    assert _put_on(client, operator, ada, status="active", clear_trial=True)["read_only"] is False
    assert client.post(ENTRIES, json=_body(codes), headers=ada.headers).status_code == 201
    assert _put_on(client, operator, ada, status="cancelled")["read_only"] is True
    assert client.post(ENTRIES, json=_body(codes), headers=ada.headers).status_code == 402


def test_the_default_plan_can_start_with_a_trial(client: TestClient, engine: Engine) -> None:
    operator = _operator(client, engine)
    trial = _plan(client, operator, "trial", trial_days=14, is_default=True, features=["ai"])
    assert trial["is_default"] is True
    plans = {
        plan["code"]: plan
        for plan in client.get(f"{PLATFORM}/plans", headers=operator.bearer).json()
    }
    assert plans["standard"]["is_default"] is False
    # The default plan cannot stop being one by itself.
    body = {"code": "trial", "name": "Trial", "is_default": False}
    assert (
        client.put(
            f"{PLATFORM}/plans/{trial['id']}", json=body, headers=operator.bearer
        ).status_code
        == 409
    )

    ada = register(client, "ada@example.com")
    plan = client.get(PLAN, headers=ada.headers).json()
    assert (plan["plan"]["code"], plan["status"], plan["read_only"]) == ("trial", "trialing", False)
    assert plan["trial_ends_at"] is not None


def test_an_operator_sees_usage_and_can_suspend(client: TestClient, engine: Engine) -> None:
    operator = _operator(client, engine)
    ada = register(client, "ada@example.com", "Acme Ltd")
    _member(client, ada, "sam@example.com", "clerk")

    summary = client.get(f"{PLATFORM}/summary", headers=operator.bearer).json()
    assert (summary["organisations"], summary["suspended"]) == (3, 0)
    found = client.get(
        f"{PLATFORM}/organisations", params={"query": "ADA@example"}, headers=operator.bearer
    ).json()
    assert found["total"] == 1
    row = found["items"][0]
    assert (row["name"], row["owner_emails"], row["usage"]["members"]) == (
        "Acme Ltd",
        ["ada@example.com"],
        2,
    )
    # Usage, not books: nothing of what was entered is in the answer.
    assert "entries" not in row and "invoices" not in row

    assert _put_on(client, operator, ada, is_active=False)["is_active"] is False
    assert client.get(ENTRIES, headers=ada.headers).status_code == 403
    assert client.get(f"{PLATFORM}/summary", headers=operator.bearer).json()["suspended"] == 1
    assert _put_on(client, operator, ada, is_active=True)["is_active"] is True
    assert client.get(ENTRIES, headers=ada.headers).status_code == 200
    assert (
        client.patch(
            f"{PLATFORM}/organisations/999999", json={}, headers=operator.bearer
        ).status_code
        == 404
    )
    assert (
        client.patch(
            f"{PLATFORM}/organisations/{ada.organisation_id}",
            json={"plan_code": "nope"},
            headers=operator.bearer,
        ).status_code
        == 422
    )

    with SessionFactory(bind=engine) as session:
        admins = session.scalars(select(User.email).where(User.is_platform_admin)).all()
    assert list(admins) == ["ops@example.com"]
