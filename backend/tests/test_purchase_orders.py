"""Purchase orders."""

from typing import Any

from fastapi.testclient import TestClient

from app.core.db import utcnow
from tests.helpers import Account, register
from tests.test_ledger import _codes, _member
from tests.test_purchases import BILLS, VENDORS, _balances, _tax_rate, _vendor

YEAR = utcnow().year
ORDERS = "/api/v1/purchases/orders"


def _body(client: TestClient, account: Account, vendor_id: int, **extra: Any) -> dict[str, Any]:
    codes = _codes(client, account)
    return {
        "vendor_id": vendor_id,
        "order_date": f"{YEAR}-03-01",
        "expected_date": f"{YEAR}-03-15",
        "lines": [
            {
                "description": "Laptops",
                "quantity": "2",
                "unit_price": "900",
                "account_id": codes["1500"],
            },
            {"description": "Delivery", "unit_price": "40", "account_id": codes["6900"]},
        ],
        **extra,
    }


def test_purchase_order_to_bill(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    vendor_id = _vendor(client, ada)
    body = _body(client, ada, vendor_id)
    body["lines"][0]["tax_rate_id"] = _tax_rate(client, ada)

    created = client.post(ORDERS, json=body, headers=ada.headers)
    assert created.status_code == 201, created.text
    order = created.json()
    assert (order["status"], order["number"], order["total"]) == ("draft", None, "2020.0000")
    path = f"{ORDERS}/{order['id']}"

    body["lines"][1]["unit_price"] = "50"
    assert client.put(path, json=body, headers=ada.headers).json()["total"] == "2030.0000"
    late = {**body, "expected_date": f"{YEAR}-02-01"}
    assert client.put(path, json=late, headers=ada.headers).status_code == 422
    # A draft cannot be billed or cancelled.
    assert client.post(f"{path}/bill", headers=ada.headers).status_code == 409
    assert client.post(f"{path}/cancel", headers=ada.headers).status_code == 409

    approved = client.post(f"{path}/approve", headers=ada.headers).json()
    assert (approved["status"], approved["number"]) == ("approved", 1)
    assert client.put(path, json=body, headers=ada.headers).status_code == 409
    assert client.delete(path, headers=ada.headers).status_code == 409
    # An order posts nothing to the ledger.
    assert _balances(client, ada) == {}

    billed = client.post(f"{path}/bill", headers=ada.headers)
    assert billed.status_code == 201, billed.text
    bill = billed.json()
    assert (bill["status"], bill["total"], bill["notes"]) == (
        "draft",
        "2030.0000",
        "From purchase order PO-0001",
    )
    assert [
        (line["description"], line["amount"], line["tax_amount"]) for line in bill["lines"]
    ] == [
        ("Laptops", "1800.0000", "180.0000"),
        ("Delivery", "50.0000", "0.0000"),
    ]
    order = client.get(path, headers=ada.headers).json()
    assert (order["status"], order["bill_id"]) == ("billed", bill["id"])
    assert client.post(f"{path}/bill", headers=ada.headers).status_code == 409
    assert client.post(f"{path}/cancel", headers=ada.headers).status_code == 409

    # If the draft bill is deleted, the order is open again and can be cancelled.
    assert client.delete(f"{BILLS}/{bill['id']}", headers=ada.headers).status_code == 204
    reopened = client.get(path, headers=ada.headers).json()
    assert (reopened["status"], reopened["bill_id"]) == ("approved", None)
    cancelled = client.post(f"{path}/cancel", headers=ada.headers)
    assert cancelled.json()["status"] == "cancelled"
    listed = client.get(ORDERS, headers=ada.headers).json()
    assert [(o["number"], o["status"]) for o in listed["items"]] == [(1, "cancelled")]


def test_purchase_order_roles_and_isolation(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    bob = register(client, "bob@example.com", "Bob & Co")
    clerk = _member(client, ada, "chen@example.com", "clerk")
    viewer = _member(client, ada, "vera@example.com", "viewer")
    vendor_id = _vendor(client, ada)
    body = _body(client, ada, vendor_id)

    assert client.post(ORDERS, json=body, headers=viewer.headers).status_code == 403
    order = client.post(ORDERS, json=body, headers=clerk.headers).json()
    path = f"{ORDERS}/{order['id']}"
    # A clerk prepares the order; approving it commits the organisation, so an accountant does.
    assert client.post(f"{path}/approve", headers=clerk.headers).status_code == 403
    assert client.post(f"{path}/approve", headers=ada.headers).status_code == 200
    assert client.post(f"{path}/bill", headers=clerk.headers).status_code == 201

    assert client.get(path, headers=bob.headers).status_code == 404
    assert client.get(ORDERS, headers=bob.headers).json()["total"] == 0
    assert client.post(ORDERS, json=body, headers=bob.headers).status_code == 404
    inactive = {"name": "Globex", "is_active": False}
    client.put(f"{VENDORS}/{vendor_id}", json=inactive, headers=ada.headers)
    assert client.post(ORDERS, json=body, headers=ada.headers).status_code == 409
