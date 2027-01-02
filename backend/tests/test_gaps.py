"""Emails about approvals, statements in one currency, and eliminations in consolidation."""

from typing import Any

from fastapi.testclient import TestClient

from app.core import mail
from tests.helpers import Account, register
from tests.test_companies import _company
from tests.test_ledger import ACCOUNTS, ENTRIES, TODAY, _codes, _member
from tests.test_tax import _party

API = "/api/v1"


def _invoice(
    client: TestClient,
    who: Account,
    customer: int,
    codes: dict[str, int],
    amount: str,
    **extra: Any,
) -> Any:
    body = {
        "customer_id": customer,
        "invoice_date": str(TODAY),
        "lines": [{"description": "Work", "unit_price": amount, "account_id": codes["4000"]}],
        **extra,
    }
    response = client.post(f"{API}/sales/invoices", json=body, headers=who.headers)
    assert response.status_code == 201, response.text
    return response.json()


def test_approvers_and_the_person_who_asked_are_emailed(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    cleo = _member(client, ada, "cleo@example.com", "accountant")
    _member(client, ada, "vera@example.com", "viewer")
    codes = _codes(client, ada)
    customer = _party(client, ada, "customer")
    client.put(
        f"{API}/approvals/rules",
        json={"kind": "invoice", "min_amount": "1000"},
        headers=ada.headers,
    )
    draft = _invoice(client, cleo, customer, codes, "2500")
    mail.outbox.clear()
    asked = client.post(
        f"{API}/approvals/requests",
        json={"kind": "invoice", "document_id": draft["id"], "note": "Big job"},
        headers=cleo.headers,
    )
    assert asked.status_code == 201, asked.text
    # Only the admin-or-above members who are not the one asking are told.
    assert [email.to for email in mail.outbox] == ["ada@example.com"]
    notice = mail.outbox[0]
    assert notice.subject == "Approval needed: invoice for Acme Ltd"
    assert "Cleo asks you to approve" in notice.body and "2,500.00" in notice.body
    assert "Their note: Big job" in notice.body and "/approvals" in notice.body

    mail.outbox.clear()
    client.post(
        f"{API}/approvals/requests/{asked.json()['id']}/approve",
        json={"note": "Go"},
        headers=ada.headers,
    )
    assert [(email.to, email.subject) for email in mail.outbox] == [
        ("cleo@example.com", "Your invoice was approved")
    ]
    assert "You can post it now." in mail.outbox[0].body


def test_a_statement_is_in_one_currency(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)
    customer = _party(client, ada, "customer")
    _invoice(client, ada, customer, codes, "100", post=True)
    euros = _invoice(
        client, ada, customer, codes, "50", post=True, currency="EUR", exchange_rate="1.1"
    )
    paid = client.post(
        f"{API}/sales/payments",
        json={
            "customer_id": customer,
            "payment_date": str(TODAY),
            "amount": "20",
            "currency": "EUR",
            "exchange_rate": "1.1",
            "deposit_account_id": codes["1010"],
            "allocations": [{"invoice_id": euros["id"], "amount": "20"}],
        },
        headers=ada.headers,
    )
    assert paid.status_code == 201, paid.text
    path = f"{API}/sales/customers/{customer}/statement"
    own = client.get(path, headers=ada.headers).json()
    assert (own["currency"], own["currencies"], own["closing_balance"]) == (
        "USD",
        ["USD", "EUR"],
        "100.0000",
    )
    assert len(own["lines"]) == 1
    foreign = client.get(path, params={"currency": "EUR"}, headers=ada.headers).json()
    assert (foreign["currency"], foreign["closing_balance"]) == ("EUR", "30.0000")
    assert [line["amount"] for line in foreign["lines"]] == ["50.0000", "-20.0000"]
    assert client.get(path, params={"currency": "eur"}, headers=ada.headers).status_code == 422


def test_balances_between_companies_are_left_out_of_consolidation(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    europe = ada.in_company(_company(client, ada, "Acme Europe")["id"])

    def account(who: Account, code: str, name: str, kind: str) -> None:
        body = {"code": code, "name": name, "type": kind, "is_intercompany": True}
        response = client.post(ACCOUNTS, json=body, headers=who.headers)
        assert response.status_code == 201, response.text
        assert response.json()["is_intercompany"] is True

    def entry(who: Account, debit: str, credit: str, amount: str) -> None:
        codes = _codes(client, who)
        body = {
            "entry_date": str(TODAY),
            "description": "Loan inside the group",
            "post": True,
            "lines": [
                {"account_id": codes[debit], "debit": amount, "credit": "0"},
                {"account_id": codes[credit], "debit": "0", "credit": amount},
            ],
        }
        assert client.post(ENTRIES, json=body, headers=who.headers).status_code == 201

    # The first company lends the second 300.
    account(ada, "1150", "Due from group companies", "asset")
    account(europe, "2150", "Due to group companies", "liability")
    entry(ada, "1150", "1010", "300")
    entry(europe, "1010", "2150", "300")
    report = client.get(f"{API}/insights/consolidation", headers=ada.headers).json()
    rows = {row["code"]: row for row in report["rows"]}
    assert (rows["1150"]["eliminated"], rows["2150"]["eliminated"], rows["1150"]["total"]) == (
        True,
        True,
        "300.0000",
    )
    # The cash only moved inside the group, and nobody outside is owed anything.
    assert (report["totals"]["asset"], report["totals"]["liability"]) == ("0.0000", "0.0000")
    assert report["elimination_difference"] == "0.0000"
    # One side records 50 more than the other: the difference is shown.
    entry(ada, "1150", "1010", "50")
    report = client.get(f"{API}/insights/consolidation", headers=ada.headers).json()
    assert report["elimination_difference"] == "50.0000"
