"""Products and services, quotations, and expenses."""

from typing import Any

from fastapi.testclient import TestClient

from tests.helpers import Account, register
from tests.test_ledger import ENTRIES, TODAY, _codes, _member
from tests.test_tax import REPORT, YEAR, _entry_lines, _party, _rate

ITEMS = "/api/v1/items"
QUOTATIONS = "/api/v1/sales/quotations"
EXPENSES = "/api/v1/purchases/expenses"
INVOICES = "/api/v1/sales/invoices"


def _item(client: TestClient, ada: Account, code: str, **body: Any) -> dict[str, Any]:
    response = client.post(ITEMS, json={"code": code, "name": code, **body}, headers=ada.headers)
    assert response.status_code == 201, response.text
    return dict(response.json())


def test_items_fill_lines_and_are_reported(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    viewer = _member(client, ada, "vera@example.com", "viewer")
    codes = _codes(client, ada)
    vat = _rate(client, ada, codes, "VAT 5%", rate="5")
    hour = _item(
        client,
        ada,
        "CONSULT",
        name="Consulting",
        kind="service",
        unit="hour",
        sale_price="150",
        income_account_id=codes["4000"],
        sale_tax_rate_id=vat,
    )
    chair = _item(
        client,
        ada,
        "CHAIR",
        kind="product",
        sale_price="80",
        purchase_price="45.5",
        income_account_id=codes["4000"],
        expense_account_id=codes["5000"],
    )
    assert (hour["sale_price"], hour["purchase_price"], hour["unit"]) == ("150.0000", None, "hour")
    assert (
        client.post(ITEMS, json={"code": "CHAIR", "name": "Again"}, headers=ada.headers).status_code
        == 409
    )
    wrong = client.post(
        ITEMS,
        json={"code": "X", "name": "X", "income_account_id": codes["6100"]},
        headers=ada.headers,
    )
    assert wrong.status_code == 422
    assert (
        client.post(ITEMS, json={"code": "Y", "name": "Y"}, headers=viewer.headers).status_code
        == 403
    )
    assert len(client.get(ITEMS, headers=viewer.headers).json()) == 2

    customer = _party(client, ada, "customer")
    vendor = _party(client, ada, "vendor")
    invoice = client.post(
        INVOICES,
        json={
            "customer_id": customer,
            "invoice_date": str(TODAY),
            "post": True,
            "lines": [
                {
                    "description": "Consulting",
                    "quantity": "4",
                    "unit_price": "150",
                    "account_id": codes["4000"],
                    "tax_rate_id": vat,
                    "item_id": hour["id"],
                },
                {
                    "description": "Chair",
                    "quantity": "2",
                    "unit_price": "80",
                    "account_id": codes["4000"],
                    "item_id": chair["id"],
                },
                {"description": "Delivery", "unit_price": "20", "account_id": codes["4000"]},
            ],
        },
        headers=ada.headers,
    )
    assert invoice.status_code == 201, invoice.text
    assert [line["item_id"] for line in invoice.json()["lines"]] == [hour["id"], chair["id"], None]
    unknown = client.post(
        INVOICES,
        json={
            "customer_id": customer,
            "invoice_date": str(TODAY),
            "lines": [
                {
                    "description": "X",
                    "unit_price": "1",
                    "account_id": codes["4000"],
                    "item_id": 999_999,
                }
            ],
        },
        headers=ada.headers,
    )
    assert unknown.status_code == 422
    bill = client.post(
        "/api/v1/purchases/bills",
        json={
            "vendor_id": vendor,
            "bill_date": str(TODAY),
            "post": True,
            "lines": [
                {
                    "description": "Chair",
                    "quantity": "10",
                    "unit_price": "45.5",
                    "account_id": codes["5000"],
                    "item_id": chair["id"],
                }
            ],
        },
        headers=ada.headers,
    )
    assert bill.status_code == 201, bill.text

    report = client.get(f"{ITEMS}/report", params=YEAR, headers=ada.headers).json()
    rows = {row["code"]: row for row in report["rows"]}
    assert (rows["CONSULT"]["quantity_sold"], rows["CONSULT"]["sales"]) == ("4.0000", "600.0000")
    assert rows["CHAIR"] == {
        "item_id": chair["id"],
        "code": "CHAIR",
        "name": "CHAIR",
        "quantity_sold": "2.0000",
        "sales": "160.0000",
        "quantity_bought": "10.0000",
        "purchases": "455.0000",
    }
    assert rows[""]["sales"] == "20.0000"
    assert (report["total_sales"], report["total_purchases"]) == ("780.0000", "455.0000")

    # An item that is used is made inactive, not deleted.
    assert client.delete(f"{ITEMS}/{chair['id']}", headers=ada.headers).status_code == 409
    retired = client.put(
        f"{ITEMS}/{chair['id']}",
        json={"code": "CHAIR", "name": "Chair", "is_active": False},
        headers=ada.headers,
    )
    assert retired.status_code == 200
    assert [
        i["code"]
        for i in client.get(ITEMS, params={"active_only": True}, headers=ada.headers).json()
    ] == ["CONSULT"]
    spare = _item(client, ada, "SPARE")
    assert client.delete(f"{ITEMS}/{spare['id']}", headers=ada.headers).status_code == 204


def test_a_quotation_becomes_an_invoice(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    clerk = _member(client, ada, "cal@example.com", "clerk")
    codes = _codes(client, ada)
    vat = _rate(client, ada, codes, "VAT 20%", rate="20")
    customer = _party(client, ada, "customer")
    body: dict[str, Any] = {
        "customer_id": customer,
        "quotation_date": str(TODAY),
        "valid_until": str(TODAY),
        "prices_include_tax": True,
        "lines": [
            {
                "description": "Website",
                "unit_price": "1200",
                "account_id": codes["4000"],
                "tax_rate_id": vat,
            }
        ],
    }
    # A clerk may prepare and send one: it posts nothing.
    draft = client.post(QUOTATIONS, json=body, headers=clerk.headers)
    assert draft.status_code == 201, draft.text
    quotation = draft.json()
    assert (
        quotation["status"],
        quotation["number"],
        quotation["total"],
        quotation["tax_total"],
    ) == (
        "draft",
        None,
        "1200.0000",
        "200.0000",
    )
    path = f"{QUOTATIONS}/{quotation['id']}"
    assert client.post(f"{path}/invoice", headers=clerk.headers).status_code == 409
    body["lines"][0]["unit_price"] = "1500"
    assert client.put(path, json=body, headers=clerk.headers).json()["total"] == "1500.0000"

    sent = client.post(f"{path}/send", headers=clerk.headers).json()
    assert (sent["status"], sent["number"]) == ("sent", 1)
    assert client.put(path, json=body, headers=clerk.headers).status_code == 409
    assert client.delete(path, headers=clerk.headers).status_code == 409
    # After its last day it shows as expired, and can still be accepted.
    later = client.get(
        path, params={"today": f"{TODAY.year + 1}-01-01"}, headers=ada.headers
    ).json()
    assert later["status"] == "expired"
    assert client.post(f"{path}/decline", headers=clerk.headers).json()["status"] == "declined"
    assert client.post(f"{path}/invoice", headers=clerk.headers).status_code == 409
    assert client.post(f"{path}/accept", headers=clerk.headers).json()["status"] == "accepted"

    pdf = client.get(f"{path}/pdf", headers=ada.headers)
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert 'filename="QUO-0001.pdf"' in pdf.headers["content-disposition"]

    made = client.post(f"{path}/invoice", headers=clerk.headers)
    assert made.status_code == 201, made.text
    invoice = made.json()
    assert (
        invoice["status"],
        invoice["total"],
        invoice["reference"],
        invoice["prices_include_tax"],
    ) == (
        "draft",
        "1500.0000",
        "QUO-0001",
        True,
    )
    assert client.get(path, headers=ada.headers).json()["status"] == "invoiced"
    assert client.post(f"{path}/invoice", headers=clerk.headers).status_code == 409
    assert client.post(f"{path}/decline", headers=clerk.headers).status_code == 409
    listed = client.get(QUOTATIONS, headers=ada.headers).json()
    assert [(q["status"], q["invoice_id"]) for q in listed["items"]] == [
        ("invoiced", invoice["id"])
    ]

    # Deleting the draft invoice opens the quotation again.
    assert client.delete(f"{INVOICES}/{invoice['id']}", headers=ada.headers).status_code == 204
    assert client.get(path, headers=ada.headers).json()["status"] == "accepted"
    # Nothing reached the ledger.
    assert client.get(ENTRIES, headers=ada.headers).json()["total"] == 0


def test_an_expense_is_posted_as_it_is_recorded(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    clerk = _member(client, ada, "cal@example.com", "clerk")
    codes = _codes(client, ada)
    vat = _rate(client, ada, codes, "VAT 20%", rate="20")
    half = _rate(client, ada, codes, "VAT 20% half", rate="20", recoverable_percent="50")
    body: dict[str, Any] = {
        "expense_date": str(TODAY),
        "paid_from_account_id": codes["1010"],
        "payee": "City Taxi",
        "reference": "R-17",
        "lines": [
            {
                "description": "Taxi to the airport",
                "account_id": codes["6900"],
                "amount": "60",
                "tax_rate_id": vat,
            },
            {
                "description": "Client lunch",
                "account_id": codes["6400"],
                "amount": "120",
                "tax_rate_id": half,
            },
            {"description": "Parking", "account_id": codes["6900"], "amount": "15"},
        ],
    }
    assert client.post(EXPENSES, json=body, headers=clerk.headers).status_code == 403
    key = {"Idempotency-Key": "expense-1"}
    recorded = client.post(EXPENSES, json=body, headers={**ada.headers, **key})
    assert recorded.status_code == 201, recorded.text
    expense = recorded.json()
    # The amounts hold the tax: 60 = 50 + 10, 120 = 100 + 20.
    assert (expense["number"], expense["subtotal"], expense["tax_total"], expense["total"]) == (
        1,
        "165.0000",
        "30.0000",
        "195.0000",
    )
    assert (expense["payee"], expense["paid_from_account_name"]) == (
        "City Taxi",
        "1010 Bank account",
    )
    # Half of the lunch's tax is a cost: 100 + 10 to marketing, 10 + 10 claimed.
    assert _entry_lines(client, ada, expense["journal_entry_id"]) == {
        "1010": "-195.00",
        "6900": "65.00",
        "6400": "110.00",
        "2100": "20.00",
    }
    again = client.post(EXPENSES, json=body, headers={**ada.headers, **key})
    assert (again.status_code, again.json()["id"]) == (200, expense["id"])

    report = client.get(REPORT, params=YEAR, headers=ada.headers).json()
    assert report["totals"]["tax_paid"] == "20.0000"
    assert report["totals"]["tax_not_recoverable"] == "10.0000"
    assert report["totals"]["purchases_net"] == "165.0000"

    # Paid from accounts payable, or to the account it came from: refused.
    owed = {**body, "paid_from_account_id": codes["2000"]}
    assert client.post(EXPENSES, json=owed, headers=ada.headers).status_code == 422
    same = {**body, "lines": [{"description": "X", "account_id": codes["1010"], "amount": "1"}]}
    assert client.post(EXPENSES, json=same, headers=ada.headers).status_code == 422
    # A vendor on file gives the payee its name.
    vendor = _party(client, ada, "vendor")
    with_vendor = client.post(
        EXPENSES,
        json={
            **body,
            "vendor_id": vendor,
            "payee": None,
            "prices_include_tax": False,
            "lines": body["lines"][:1],
        },
        headers=ada.headers,
    ).json()
    assert (with_vendor["payee"], with_vendor["total"], with_vendor["number"]) == (
        "Globex",
        "72.0000",
        2,
    )

    voided = client.post(
        f"{EXPENSES}/{expense['id']}/void", json={"entry_date": str(TODAY)}, headers=ada.headers
    )
    assert voided.status_code == 200, voided.text
    assert voided.json()["status"] == "void"
    assert (
        client.post(
            f"{EXPENSES}/{expense['id']}/void", json={"entry_date": str(TODAY)}, headers=ada.headers
        ).status_code
        == 409
    )
    listed = client.get(EXPENSES, headers=ada.headers).json()
    assert [(e["number"], e["status"]) for e in listed["items"]] == [(2, "posted"), (1, "void")]
    assert (
        client.get(REPORT, params=YEAR, headers=ada.headers).json()["totals"]["tax_paid"]
        == "12.0000"
    )
    # The entry of an expense is undone by voiding the expense, not by reversing it.
    entry_id = with_vendor["journal_entry_id"]
    refused = client.post(
        f"{ENTRIES}/{entry_id}/reverse", json={"entry_date": str(TODAY)}, headers=ada.headers
    )
    assert refused.status_code == 409
    assert "an expense" in refused.json()["detail"]
