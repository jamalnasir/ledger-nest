"""Custom roles, company access for members, posting limits and the second person."""

from typing import Any

from fastapi.testclient import TestClient

from tests.helpers import Account
from tests.helpers import register as _register
from tests.test_ledger import ENTRIES, TODAY, _body, _codes, _member

ROLES = "/api/v1/organisations/current/roles"
MEMBERS = "/api/v1/organisations/current/members"
COMPANIES = "/api/v1/organisations/current/companies"
INVOICES = "/api/v1/sales/invoices"
ME = "/api/v1/organisations/current"


def _role(client: TestClient, owner: Account, name: str, **body: Any) -> dict[str, Any]:
    response = client.post(ROLES, json={"name": name, **body}, headers=owner.headers)
    assert response.status_code == 201, response.text
    return dict(response.json())


def _give(client: TestClient, owner: Account, email: str, **body: Any) -> dict[str, Any]:
    members = client.get(MEMBERS, headers=owner.headers).json()
    member_id = next(m["id"] for m in members if m["email"] == email)
    response = client.patch(f"{MEMBERS}/{member_id}", json=body, headers=owner.headers)
    assert response.status_code == 200, response.text
    return dict(response.json())


def test_a_custom_role_sets_a_level_for_each_module(client: TestClient) -> None:
    ada = _register(client, "ada@example.com")
    sam = _member(client, ada, "sam@example.com", "viewer")
    codes = _codes(client, ada)
    role = _role(client, ada, "Sales desk", permissions={"sales": "post", "reports": "view"})
    assert role["permissions"] == {
        "ledger": "none",
        "sales": "post",
        "purchases": "none",
        "inventory": "none",
        "banking": "none",
        "reports": "view",
    }
    assert (
        client.post(
            ROLES, json={"name": "Sales desk", "permissions": {}}, headers=ada.headers
        ).status_code
        == 409
    )
    assert (
        client.post(
            ROLES, json={"name": "X", "permissions": {"payroll": "view"}}, headers=ada.headers
        ).status_code
        == 422
    )
    assert client.get(ROLES, headers=sam.headers).status_code == 403

    member = _give(client, ada, sam.email, custom_role_id=role["id"])
    assert (member["role"], member["custom_role_name"]) == ("viewer", "Sales desk")
    mine = client.get(ME, headers=sam.headers).json()
    assert mine["custom_role_name"] == "Sales desk"
    assert mine["permissions"]["sales"] == "post"

    # Sales: may post. Ledger, purchases and banking: hidden. Reports: may read.
    customer = client.post("/api/v1/sales/customers", json={"name": "Globex"}, headers=sam.headers)
    assert customer.status_code == 201, customer.text
    invoice = client.post(
        INVOICES,
        json={
            "customer_id": customer.json()["id"],
            "invoice_date": str(TODAY),
            "post": True,
            "lines": [{"description": "Work", "unit_price": "100", "account_id": codes["4000"]}],
        },
        headers=sam.headers,
    )
    assert invoice.status_code == 201, invoice.text
    assert client.get(ENTRIES, headers=sam.headers).status_code == 403
    assert client.get("/api/v1/purchases/bills", headers=sam.headers).status_code == 403
    assert client.get("/api/v1/banking/accounts", headers=sam.headers).status_code == 403
    assert client.get("/api/v1/ledger/trial-balance", headers=sam.headers).status_code == 200
    # A custom role never runs the organisation.
    assert client.get(MEMBERS, headers=sam.headers).status_code == 403

    # A role in use cannot be deleted; back on a built-in role it can.
    assert client.delete(f"{ROLES}/{role['id']}", headers=ada.headers).status_code == 409
    assert _give(client, ada, sam.email, role="clerk")["custom_role_id"] is None
    assert client.get(ENTRIES, headers=sam.headers).status_code == 200
    assert client.delete(f"{ROLES}/{role['id']}", headers=ada.headers).status_code == 204


def test_a_role_of_another_organisation_cannot_be_used(client: TestClient) -> None:
    ada = _register(client, "ada@example.com")
    eve = _register(client, "eve@example.com", "Rival Ltd")
    _member(client, ada, "sam@example.com", "viewer")
    theirs = _role(client, eve, "Theirs", permissions={"ledger": "admin"})
    members = client.get(MEMBERS, headers=ada.headers).json()
    sam_id = next(m["id"] for m in members if m["email"] == "sam@example.com")
    response = client.patch(
        f"{MEMBERS}/{sam_id}", json={"custom_role_id": theirs["id"]}, headers=ada.headers
    )
    assert response.status_code == 404
    assert (
        client.put(
            f"{ROLES}/{theirs['id']}", json={"name": "Mine", "permissions": {}}, headers=ada.headers
        ).status_code
        == 404
    )


def test_a_posting_limit_stops_large_postings(client: TestClient) -> None:
    ada = _register(client, "ada@example.com")
    sam = _member(client, ada, "sam@example.com", "viewer")
    codes = _codes(client, ada)
    role = _role(
        client, ada, "Junior", permissions={"ledger": "post", "sales": "post"}, post_limit="500"
    )
    _give(client, ada, sam.email, custom_role_id=role["id"])

    small = client.post(ENTRIES, json=_body(codes, amount="500", post=True), headers=sam.headers)
    assert small.status_code == 201, small.text
    large = client.post(ENTRIES, json=_body(codes, amount="500.01", post=True), headers=sam.headers)
    assert large.status_code == 403
    assert "posting limit" in large.json()["detail"]

    # A draft above the limit can be prepared, and posted by someone without the limit.
    draft = client.post(ENTRIES, json=_body(codes, amount="900"), headers=sam.headers).json()
    assert client.post(f"{ENTRIES}/{draft['id']}/post", headers=sam.headers).status_code == 403
    assert client.post(f"{ENTRIES}/{draft['id']}/post", headers=ada.headers).status_code == 200

    # The limit holds for documents too.
    customer = client.post(
        "/api/v1/sales/customers", json={"name": "Globex"}, headers=ada.headers
    ).json()
    invoice = client.post(
        INVOICES,
        json={
            "customer_id": customer["id"],
            "invoice_date": str(TODAY),
            "post": True,
            "lines": [{"description": "Work", "unit_price": "501", "account_id": codes["4000"]}],
        },
        headers=sam.headers,
    )
    assert invoice.status_code == 403


def test_a_company_can_ask_for_a_second_person(client: TestClient) -> None:
    ada = _register(client, "ada@example.com")
    sam = _member(client, ada, "sam@example.com", "accountant")
    codes = _codes(client, ada)
    company = client.get(COMPANIES, headers=ada.headers).json()[0]
    profile = {
        "name": company["name"],
        "base_currency": company["base_currency"],
        "require_second_person": True,
    }
    updated = client.put(f"{COMPANIES}/{company['id']}", json=profile, headers=ada.headers)
    assert updated.status_code == 200, updated.text
    assert updated.json()["require_second_person"] is True

    # Nobody can prepare and post in one step, or post their own draft.
    assert (
        client.post(ENTRIES, json=_body(codes, post=True), headers=sam.headers).status_code == 403
    )
    draft = client.post(ENTRIES, json=_body(codes), headers=sam.headers).json()
    own = client.post(f"{ENTRIES}/{draft['id']}/post", headers=sam.headers)
    assert own.status_code == 403
    assert "someone else" in own.json()["detail"]
    posted = client.post(f"{ENTRIES}/{draft['id']}/post", headers=ada.headers)
    assert posted.status_code == 200
    # Reversing is one step, and stays possible.
    reversal = client.post(
        f"{ENTRIES}/{draft['id']}/reverse",
        json={"entry_date": posted.json()["entry_date"]},
        headers=ada.headers,
    )
    assert reversal.status_code == 201, reversal.text

    customer = client.post(
        "/api/v1/sales/customers", json={"name": "Globex"}, headers=ada.headers
    ).json()
    invoice = client.post(
        INVOICES,
        json={
            "customer_id": customer["id"],
            "invoice_date": str(TODAY),
            "lines": [{"description": "Work", "unit_price": "100", "account_id": codes["4000"]}],
        },
        headers=sam.headers,
    ).json()
    assert client.post(f"{INVOICES}/{invoice['id']}/post", headers=sam.headers).status_code == 403
    assert client.post(f"{INVOICES}/{invoice['id']}/post", headers=ada.headers).status_code == 200


def test_a_member_can_be_limited_to_some_companies(client: TestClient) -> None:
    ada = _register(client, "ada@example.com")
    sam = _member(client, ada, "sam@example.com", "accountant")
    first = client.get(COMPANIES, headers=ada.headers).json()[0]
    second = client.post(
        COMPANIES, json={"name": "Acme Europe", "base_currency": "EUR"}, headers=ada.headers
    ).json()

    assert client.get(ENTRIES, headers=sam.in_company(second["id"]).headers).status_code == 200
    member = _give(client, ada, sam.email, company_ids=[second["id"]])
    assert member["company_ids"] == [second["id"]]

    # The first company is closed to Sam, and is no longer in their list.
    assert client.get(ENTRIES, headers=sam.in_company(first["id"]).headers).status_code == 403
    assert client.get(ENTRIES, headers=sam.in_company(second["id"]).headers).status_code == 200
    mine = client.get(ME, headers=sam.headers).json()
    assert [c["id"] for c in mine["companies"]] == [second["id"]]
    # With no company named, Sam lands in the one they may use.
    accounts = client.get("/api/v1/ledger/accounts", headers=sam.headers)
    assert accounts.status_code == 200

    assert _give(client, ada, sam.email, company_ids=[])["company_ids"] == []
    assert client.get(ENTRIES, headers=sam.in_company(first["id"]).headers).status_code == 200
    bad = client.patch(
        f"{MEMBERS}/{member['id']}", json={"company_ids": [999_999]}, headers=ada.headers
    )
    assert bad.status_code == 422
