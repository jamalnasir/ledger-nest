"""Cash flow statement and customer statements."""

from datetime import date
from typing import Any

from fastapi.testclient import TestClient

from app.core.db import utcnow
from tests.helpers import Account, register
from tests.test_ledger import ACCOUNTS, _codes, _post

YEAR = utcnow().year
CASH_FLOW = "/api/v1/reports/cash-flow"


def _bank(client: TestClient, account: Account, code: str = "1010") -> None:
    body = {"name": f"Bank {code}", "account_id": _codes(client, account)[code]}
    assert (
        client.post("/api/v1/banking/accounts", json=body, headers=account.headers).status_code
        == 201
    )


def _flow(client: TestClient, account: Account, start: str, end: str) -> Any:
    return client.get(
        CASH_FLOW, params={"date_from": start, "date_to": end}, headers=account.headers
    ).json()


def _lines(section: list[dict[str, Any]]) -> list[tuple[str, str]]:
    return [(line["code"], line["amount"].removesuffix(".0000")) for line in section]


def test_cash_flow_statement(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    _bank(client, ada)
    for amount, debit, credit, month in (
        ("1000", "1010", "3000", 1),  # owner puts money in
        ("400", "1500", "1010", 1),  # equipment bought
        ("600", "1100", "4000", 2),  # sale on credit
        ("250", "1010", "1100", 2),  # part of it collected
        ("90", "6100", "2000", 2),  # rent bill, not paid yet
        ("500", "1010", "2300", 3),  # loan received
        ("40", "6700", "1510", 3),  # depreciation
    ):
        _post(client, ada, amount=amount, debit=debit, credit=credit, on=date(YEAR, month, 5))

    year = _flow(client, ada, f"{YEAR}-01-01", f"{YEAR}-12-31")
    assert (year["cash_accounts"], year["net_profit"]) == (1, "470.0000")
    # Receivables rose by 350 (cash not collected); payables and depreciation kept cash.
    assert _lines(year["operating"]) == [("1100", "-350"), ("1510", "40"), ("2000", "90")]
    assert _lines(year["investing"]) == [("1500", "-400")]
    assert _lines(year["financing"]) == [("2300", "500"), ("3000", "1000")]
    assert [year[key] for key in ("total_operating", "total_investing", "total_financing")] == [
        "250.0000",
        "-400.0000",
        "1500.0000",
    ]
    assert (year["opening_cash"], year["net_change"], year["closing_cash"]) == (
        "0.0000",
        "1350.0000",
        "1350.0000",
    )

    # A later period starts from the cash at the end of the one before.
    march = _flow(client, ada, f"{YEAR}-03-01", f"{YEAR}-03-31")
    assert (march["opening_cash"], march["net_change"], march["closing_cash"]) == (
        "850.0000",
        "500.0000",
        "1350.0000",
    )
    assert (march["net_profit"], _lines(march["operating"])) == ("-40.0000", [("1510", "40")])

    backwards = client.get(
        CASH_FLOW,
        params={"date_from": f"{YEAR}-03-01", "date_to": f"{YEAR}-02-01"},
        headers=ada.headers,
    )
    assert backwards.status_code == 422


def test_cash_flow_follows_the_section_chosen_for_an_account(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    _bank(client, ada)
    accounts = {a["code"]: a for a in client.get(ACCOUNTS, headers=ada.headers).json()}
    assert (accounts["1500"]["cash_flow"], accounts["1100"]["cash_flow"]) == ("investing", None)
    _post(client, ada, amount="300", debit="1200", credit="1010", on=date(YEAR, 1, 5))

    whole_year = (f"{YEAR}-01-01", f"{YEAR}-12-31")
    assert _lines(_flow(client, ada, *whole_year)["operating"]) == [("1200", "-300")]
    inventory = accounts["1200"]
    changed = client.patch(
        f"{ACCOUNTS}/{inventory['id']}",
        json={"code": "1200", "name": inventory["name"], "cash_flow": "investing"},
        headers=ada.headers,
    )
    assert changed.json()["cash_flow"] == "investing"
    moved = _flow(client, ada, *whole_year)
    assert (moved["operating"], _lines(moved["investing"])) == ([], [("1200", "-300")])

    # Without bank accounts there is no cash to follow.
    bob = register(client, "bob@example.com", "Bob & Co")
    assert _flow(client, bob, *whole_year)["cash_accounts"] == 0


def test_customer_statement(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)
    headers = ada.headers
    customer = client.post(
        "/api/v1/sales/customers", json={"name": "Globex"}, headers=headers
    ).json()

    def invoice(amount: str, on: str, kind: str = "invoice") -> Any:
        body = {
            "customer_id": customer["id"],
            "invoice_date": on,
            "kind": kind,
            "post": True,
            "lines": [{"description": "Work", "unit_price": amount, "account_id": codes["4000"]}],
        }
        return client.post("/api/v1/sales/invoices", json=body, headers=headers).json()

    january = invoice("100", f"{YEAR}-01-10")
    invoice("200", f"{YEAR}-02-10")
    invoice("30", f"{YEAR}-02-15", "credit_note")
    voided = invoice("999", f"{YEAR}-02-20")
    client.post(
        f"/api/v1/sales/invoices/{voided['id']}/void",
        json={"entry_date": f"{YEAR}-02-20"},
        headers=headers,
    )
    payment = {
        "customer_id": customer["id"],
        "payment_date": f"{YEAR}-02-25",
        "amount": "150",
        "deposit_account_id": codes["1010"],
        "reference": "BT7",
        "allocations": [{"invoice_id": january["id"], "amount": "100"}],
    }
    assert client.post("/api/v1/sales/payments", json=payment, headers=headers).status_code == 201

    statement = client.get(
        f"/api/v1/sales/customers/{customer['id']}/statement",
        params={"date_from": f"{YEAR}-02-01", "date_to": f"{YEAR}-02-28"},
        headers=headers,
    ).json()
    assert (statement["opening_balance"], statement["closing_balance"]) == ("100.0000", "120.0000")
    assert [
        (line["kind"], line["number"], line["amount"], line["balance"])
        for line in statement["lines"]
    ] == [
        ("invoice", 2, "200.0000", "300.0000"),
        ("credit_note", 1, "-30.0000", "270.0000"),
        ("payment", 1, "-150.0000", "120.0000"),
    ]
    assert statement["lines"][2]["reference"] == "BT7"
    customers = client.get("/api/v1/sales/customers", headers=headers).json()
    assert customers[0]["balance"] == statement["closing_balance"]


def test_dashboard(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)
    headers = ada.headers
    today = utcnow().date()
    empty = client.get("/api/v1/reports/dashboard", headers=headers).json()
    assert (empty["cash"], empty["bank_accounts"], empty["net_profit"]) == ("0.0000", 0, "0.0000")
    assert len(empty["months"]) == 6
    assert empty["months"][-1]["month"] == str(today.replace(day=1))

    _bank(client, ada)
    _post(client, ada, amount="1000", debit="1010", credit="3000", on=today)
    _post(client, ada, amount="120", debit="6100", credit="1010", on=today)
    customer = client.post(
        "/api/v1/sales/customers", json={"name": "Globex"}, headers=headers
    ).json()
    vendor = client.post(
        "/api/v1/purchases/vendors", json={"name": "Initech"}, headers=headers
    ).json()
    line = {"description": "Work", "unit_price": "400"}
    invoice = {
        "customer_id": customer["id"],
        "invoice_date": str(today),
        "due_date": str(today),
        "lines": [{**line, "account_id": codes["4000"]}],
    }
    assert (
        client.post(
            "/api/v1/sales/invoices", json={**invoice, "post": True}, headers=headers
        ).status_code
        == 201
    )
    assert client.post("/api/v1/sales/invoices", json=invoice, headers=headers).status_code == 201
    bill = {
        "vendor_id": vendor["id"],
        "bill_date": str(today),
        "post": True,
        "lines": [{**line, "unit_price": "90", "account_id": codes["6300"]}],
    }
    assert client.post("/api/v1/purchases/bills", json=bill, headers=headers).status_code == 201

    data = client.get("/api/v1/reports/dashboard", headers=headers).json()
    assert (data["cash"], data["bank_accounts"]) == ("880.0000", 1)
    assert (data["receivables"], data["receivables_overdue"]) == ("400.0000", "0.0000")
    assert (data["payables"], data["payables_overdue"]) == ("90.0000", "0.0000")
    assert (data["draft_invoices"], data["draft_bills"], data["draft_entries"]) == (1, 0, 0)
    assert (data["income"], data["expenses"], data["net_profit"]) == (
        "400.0000",
        "210.0000",
        "190.0000",
    )
    assert (data["months"][-1]["income"], data["months"][-1]["expenses"]) == (
        "400.0000",
        "210.0000",
    )
    assert data["year_start"] == f"{YEAR}-01-01"

    # Another organisation sees none of it.
    bob = register(client, "bob@example.com", "Bob & Co")
    assert client.get("/api/v1/reports/dashboard", headers=bob.headers).json()["cash"] == "0.0000"
