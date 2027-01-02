"""Purchases: vendors, bills, payments made and aged payables."""

from decimal import Decimal
from typing import Any

from fastapi.testclient import TestClient

from app.core.db import utcnow
from tests.helpers import Account, register
from tests.test_ledger import ENTRIES, _codes, _member, _period_id

YEAR = utcnow().year
VENDORS = "/api/v1/purchases/vendors"
TAX_RATES = "/api/v1/sales/tax-rates"
SETTINGS = "/api/v1/purchases/settings"
BILLS = "/api/v1/purchases/bills"
PAYMENTS = "/api/v1/purchases/payments"
AGED = "/api/v1/purchases/aged-payables"
TRIAL_BALANCE = "/api/v1/ledger/trial-balance"
MARCH_10 = f"{YEAR}-03-10"


def _vendor(client: TestClient, account: Account, name: str = "Globex", **extra: Any) -> int:
    response = client.post(VENDORS, json={"name": name, **extra}, headers=account.headers)
    assert response.status_code == 201, response.text
    return int(response.json()["id"])


def _tax_rate(client: TestClient, account: Account, rate: str = "10") -> int:
    response = client.post(
        TAX_RATES,
        json={
            "name": f"Sales tax {rate}%",
            "rate": rate,
            "account_id": _codes(client, account)["2100"],
        },
        headers=account.headers,
    )
    assert response.status_code == 201, response.text
    return int(response.json()["id"])


def _bill_body(
    client: TestClient,
    account: Account,
    vendor_id: int,
    amount: str = "100",
    *,
    on: str = MARCH_10,
    **extra: Any,
) -> dict[str, Any]:
    return {
        "vendor_id": vendor_id,
        "bill_date": on,
        "lines": [
            {
                "description": "Consulting",
                "unit_price": amount,
                "account_id": _codes(client, account)["6300"],
            }
        ],
        **extra,
    }


def _bill(client: TestClient, account: Account, vendor_id: int, *args: Any, **kwargs: Any) -> Any:
    """A posted bill."""
    body = _bill_body(client, account, vendor_id, *args, post=True, **kwargs)
    response = client.post(BILLS, json=body, headers=account.headers)
    assert response.status_code == 201, response.text
    return response.json()


def _pay(
    client: TestClient,
    account: Account,
    vendor_id: int,
    allocations: dict[int, str],
    *,
    on: str = MARCH_10,
    amount: str | None = None,
    headers: dict[str, str] | None = None,
    **extra: Any,
) -> Any:
    total = amount or str(sum(Decimal(value) for value in allocations.values()))
    return client.post(
        PAYMENTS,
        json={
            "vendor_id": vendor_id,
            "payment_date": on,
            "amount": total,
            "payment_account_id": _codes(client, account)["1010"],
            "allocations": [
                {"bill_id": bill_id, "amount": value} for bill_id, value in allocations.items()
            ],
            **extra,
        },
        headers={**account.headers, **(headers or {})},
    )


def _balances(client: TestClient, account: Account) -> dict[str, str]:
    """Trial balance at year end: each account's debit balance, negative for a credit one."""
    report = client.get(
        TRIAL_BALANCE, params={"as_of": f"{YEAR}-12-31"}, headers=account.headers
    ).json()
    return {
        row["code"]: str(Decimal(row["debit"]) - Decimal(row["credit"])) for row in report["rows"]
    }


# --- Vendors and settings ----------------------------------------------------------


def test_vendors(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    vendor_id = _vendor(client, ada, email="ap@globex.example", payment_terms_days=14)

    duplicate = client.post(VENDORS, json={"name": "Globex"}, headers=ada.headers)
    assert duplicate.status_code == 409

    updated = client.put(
        f"{VENDORS}/{vendor_id}",
        json={"name": "Globex Corp", "payment_terms_days": 45, "is_active": False},
        headers=ada.headers,
    )
    assert updated.status_code == 200
    assert updated.json()["email"] is None
    listed = client.get(VENDORS, headers=ada.headers).json()
    assert [(c["name"], c["payment_terms_days"], c["is_active"], c["balance"]) for c in listed] == [
        ("Globex Corp", 45, False, "0.0000")
    ]

    # An inactive vendor gets no new bills.
    refused = client.post(BILLS, json=_bill_body(client, ada, vendor_id), headers=ada.headers)
    assert refused.status_code == 409

    assert client.delete(f"{VENDORS}/{vendor_id}", headers=ada.headers).status_code == 204
    assert client.get(VENDORS, headers=ada.headers).json() == []


def test_a_vendor_with_bills_cannot_be_deleted(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    vendor_id = _vendor(client, ada)
    client.post(BILLS, json=_bill_body(client, ada, vendor_id), headers=ada.headers)
    assert client.delete(f"{VENDORS}/{vendor_id}", headers=ada.headers).status_code == 409


def test_purchase_settings(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)
    # The default chart's payables account is used until another one is chosen.
    assert client.get(SETTINGS, headers=ada.headers).json() == {"payable_account_id": codes["2000"]}
    wrong_type = client.put(
        SETTINGS, json={"payable_account_id": codes["1100"]}, headers=ada.headers
    )
    assert wrong_type.status_code == 422
    chosen = client.put(SETTINGS, json={"payable_account_id": codes["2200"]}, headers=ada.headers)
    assert chosen.json() == {"payable_account_id": codes["2200"]}

    bill = _bill(client, ada, _vendor(client, ada))
    entry = client.get(f"{ENTRIES}/{bill['journal_entry_id']}", headers=ada.headers).json()
    assert entry["lines"][0]["account_code"] == "2200"


# --- Bills ------------------------------------------------------------------------


def test_draft_bill_totals_edit_and_delete(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)
    vendor_id = _vendor(client, ada, payment_terms_days=14)
    body: dict[str, Any] = {
        "vendor_id": vendor_id,
        "bill_date": MARCH_10,
        "reference": "PO-77",
        "lines": [
            {
                "description": "Widgets",
                "quantity": "3",
                "unit_price": "19.99",
                "account_id": codes["6300"],
                "tax_rate_id": _tax_rate(client, ada),
            },
            {"description": "Delivery", "unit_price": "100", "account_id": codes["1500"]},
        ],
    }
    created = client.post(BILLS, json=body, headers=ada.headers)
    assert created.status_code == 201, created.text
    bill = created.json()
    assert (bill["status"], bill["number"]) == ("draft", None)
    assert bill["due_date"] == f"{YEAR}-03-24"
    # Tax is 10% of 59.97 = 5.997, rounded to 6.00.
    assert [(line["amount"], line["tax_amount"]) for line in bill["lines"]] == [
        ("59.9700", "6.0000"),
        ("100.0000", "0.0000"),
    ]
    assert (bill["subtotal"], bill["tax_total"], bill["total"]) == (
        "159.9700",
        "6.0000",
        "165.9700",
    )
    assert bill["balance"] == "0.0000"  # nothing is owed on a draft

    path = f"{BILLS}/{bill['id']}"
    body["lines"] = body["lines"][1:]
    body["due_date"] = f"{YEAR}-04-30"
    edited = client.put(path, json=body, headers=ada.headers).json()
    assert (edited["total"], edited["due_date"]) == ("100.0000", f"{YEAR}-04-30")
    assert len(edited["lines"]) == 1

    body["due_date"] = f"{YEAR}-03-01"
    assert client.put(path, json=body, headers=ada.headers).status_code == 422
    body["due_date"] = None
    body["lines"][0]["account_id"] = codes["4000"]  # an income account
    assert client.put(path, json=body, headers=ada.headers).status_code == 422

    assert client.delete(path, headers=ada.headers).status_code == 204
    assert client.get(path, headers=ada.headers).status_code == 404
    # A draft posts nothing to the ledger.
    assert _balances(client, ada) == {}


def test_posting_an_bill_posts_a_journal_entry(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    vendor_id = _vendor(client, ada)
    body = _bill_body(client, ada, vendor_id, "200")
    body["lines"][0]["tax_rate_id"] = _tax_rate(client, ada)
    draft = client.post(BILLS, json=body, headers=ada.headers).json()
    path = f"{BILLS}/{draft['id']}"

    posted = client.post(f"{path}/post", headers=ada.headers)
    assert posted.status_code == 200, posted.text
    bill = posted.json()
    assert (bill["status"], bill["number"]) == ("posted", 1)
    assert (bill["total"], bill["amount_paid"], bill["balance"]) == (
        "220.0000",
        "0.0000",
        "220.0000",
    )

    entry = client.get(f"{ENTRIES}/{bill['journal_entry_id']}", headers=ada.headers).json()
    assert entry["description"] == "Bill BILL-0001 from Globex"
    assert (entry["source_type"], entry["source_id"]) == ("bill", bill["id"])
    assert [(row["account_code"], row["debit"], row["credit"]) for row in entry["lines"]] == [
        ("2000", "0.0000", "220.0000"),
        ("6300", "200.0000", "0.0000"),
        ("2100", "20.0000", "0.0000"),
    ]
    # Tax on a bill can be claimed back, so it is a debit on the tax account.
    assert _balances(client, ada) == {"2000": "-220.0000", "2100": "20.0000", "6300": "200.0000"}

    # A posted bill cannot be changed, deleted or posted again.
    assert client.put(path, json=body, headers=ada.headers).status_code == 409
    assert client.delete(path, headers=ada.headers).status_code == 409
    assert client.post(f"{path}/post", headers=ada.headers).status_code == 409
    # Its journal entry is undone by voiding the bill, not by reversing the entry.
    reverse = client.post(
        f"{ENTRIES}/{entry['id']}/reverse", json={"entry_date": MARCH_10}, headers=ada.headers
    )
    assert reverse.status_code == 409
    assert "bill" in reverse.json()["detail"]

    assert _bill(client, ada, vendor_id)["number"] == 2
    listed = client.get(BILLS, params={"status": "posted"}, headers=ada.headers).json()
    assert (listed["total"], [i["number"] for i in listed["items"]]) == (2, [2, 1])
    assert client.get(VENDORS, headers=ada.headers).json()[0]["balance"] == "320.0000"


def test_an_bill_that_cannot_be_posted_keeps_its_number_free(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    vendor_id = _vendor(client, ada)
    closed = client.post(
        f"/api/v1/ledger/periods/{_period_id(client, ada, 2)}/close", headers=ada.headers
    )
    assert closed.status_code == 200

    body = _bill_body(client, ada, vendor_id, on=f"{YEAR}-02-10", post=True)
    refused = client.post(BILLS, json=body, headers=ada.headers)
    assert refused.status_code == 409
    assert client.get(BILLS, headers=ada.headers).json()["total"] == 0

    zero = _bill_body(client, ada, vendor_id, "0", post=True)
    assert client.post(BILLS, json=zero, headers=ada.headers).status_code == 422

    assert _bill(client, ada, vendor_id)["number"] == 1


# --- Payments ------------------------------------------------------------------------


def test_payments_reduce_what_is_owed(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    vendor_id = _vendor(client, ada)
    first = _bill(client, ada, vendor_id, "100")
    second = _bill(client, ada, vendor_id, "250")

    paid = _pay(client, ada, vendor_id, {first["id"]: "100", second["id"]: "50"}, reference="BT1")
    assert paid.status_code == 201, paid.text
    payment = paid.json()
    assert (payment["number"], payment["status"], payment["amount"]) == (1, "posted", "150.0000")
    assert [(a["bill_number"], a["amount"]) for a in payment["allocations"]] == [
        (1, "100.0000"),
        (2, "50.0000"),
    ]

    entry = client.get(f"{ENTRIES}/{payment['journal_entry_id']}", headers=ada.headers).json()
    assert entry["description"] == "Payment VPAY-0001 to Globex"
    assert entry["source_type"] == "vendor_payment"
    assert [(row["account_code"], row["debit"], row["credit"]) for row in entry["lines"]] == [
        ("2000", "150.0000", "0.0000"),
        ("1010", "0.0000", "150.0000"),
    ]
    assert _balances(client, ada) == {
        "1010": "-150.0000",
        "2000": "-200.0000",
        "6300": "350.0000",
    }

    bills = {
        i["number"]: (i["amount_paid"], i["balance"])
        for i in client.get(BILLS, headers=ada.headers).json()["items"]
    }
    assert bills == {1: ("100.0000", "0.0000"), 2: ("50.0000", "200.0000")}
    detail = client.get(f"{BILLS}/{second['id']}", headers=ada.headers).json()
    assert [(p["number"], p["amount"]) for p in detail["payments"]] == [(1, "50.0000")]
    open_bills = client.get(f"{VENDORS}/{vendor_id}/open-bills", headers=ada.headers).json()
    assert [(i["number"], i["balance"]) for i in open_bills] == [(2, "200.0000")]
    assert client.get(VENDORS, headers=ada.headers).json()[0]["balance"] == "200.0000"
    assert client.get(PAYMENTS, headers=ada.headers).json()["total"] == 1


def test_payment_rules(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)
    globex = _vendor(client, ada)
    initech = _vendor(client, ada, "Initech")
    bill = _bill(client, ada, globex, "100")
    other = _bill(client, ada, initech, "100")
    draft = client.post(BILLS, json=_bill_body(client, ada, globex), headers=ada.headers).json()

    too_much = _pay(client, ada, globex, {bill["id"]: "100.01"})
    assert too_much.status_code == 409
    assert "100.00 left to pay" in too_much.json()["detail"]
    # The amounts against bills cannot add up to more than the payment.
    assert _pay(client, ada, globex, {bill["id"]: "60"}, amount="50").status_code == 422
    assert _pay(client, ada, globex, {other["id"]: "10"}).status_code == 422
    assert _pay(client, ada, globex, {draft["id"]: "10"}).status_code == 409
    into_income = _pay(client, ada, globex, {bill["id"]: "10"}, payment_account_id=codes["4000"])
    assert into_income.status_code == 422
    into_payables = _pay(client, ada, globex, {bill["id"]: "10"}, payment_account_id=codes["2000"])
    assert into_payables.status_code == 422
    assert client.get(PAYMENTS, headers=ada.headers).json()["total"] == 0

    assert _pay(client, ada, globex, {bill["id"]: "70"}).status_code == 201
    assert _pay(client, ada, globex, {bill["id"]: "30.01"}).status_code == 409
    assert _pay(client, ada, globex, {bill["id"]: "30"}).json()["number"] == 2


def test_a_repeated_payment_request_records_one_payment(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    vendor_id = _vendor(client, ada)
    bill = _bill(client, ada, vendor_id, "100")
    key = {"Idempotency-Key": "payment-1"}

    first = _pay(client, ada, vendor_id, {bill["id"]: "40"}, headers=key)
    again = _pay(client, ada, vendor_id, {bill["id"]: "40"}, headers=key)
    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json()["id"] == first.json()["id"]
    different = _pay(client, ada, vendor_id, {bill["id"]: "41"}, headers=key)
    assert different.status_code == 422
    assert client.get(PAYMENTS, headers=ada.headers).json()["total"] == 1


def test_voiding_a_payment_and_an_bill(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    vendor_id = _vendor(client, ada)
    bill = _bill(client, ada, vendor_id, "100")
    payment = _pay(client, ada, vendor_id, {bill["id"]: "100"}).json()
    bill_path, payment_path = f"{BILLS}/{bill['id']}", f"{PAYMENTS}/{payment['id']}"
    void = {"entry_date": f"{YEAR}-03-15"}

    # A paid bill cannot be voided.
    assert client.post(f"{bill_path}/void", json=void, headers=ada.headers).status_code == 409

    voided = client.post(f"{payment_path}/void", json=void, headers=ada.headers)
    assert voided.status_code == 200, voided.text
    assert voided.json()["status"] == "void"
    assert client.post(f"{payment_path}/void", json=void, headers=ada.headers).status_code == 409
    owed = client.get(bill_path, headers=ada.headers).json()
    assert (owed["amount_paid"], owed["balance"], owed["payments"]) == ("0.0000", "100.0000", [])
    assert _balances(client, ada) == {"1010": "0.0000", "2000": "-100.0000", "6300": "100.0000"}

    gone = client.post(f"{bill_path}/void", json=void, headers=ada.headers)
    assert gone.status_code == 200, gone.text
    assert (gone.json()["status"], gone.json()["balance"]) == ("void", "0.0000")
    assert client.post(f"{bill_path}/void", json=void, headers=ada.headers).status_code == 409
    assert _pay(client, ada, vendor_id, {bill["id"]: "10"}).status_code == 409
    assert set(_balances(client, ada).values()) == {"0.0000"}
    assert client.get(VENDORS, headers=ada.headers).json()[0]["balance"] == "0.0000"

    # The number of a void bill is not used again.
    assert _bill(client, ada, vendor_id)["number"] == 2
    entries = client.get(ENTRIES, headers=ada.headers).json()["items"]
    voids = [e["description"] for e in entries if e["reverses_id"] is not None]
    assert sorted(voids) == ["Void of bill BILL-0001", "Void of payment VPAY-0001"]


# --- Vendor credits and prepayments --------------------------------------------------


def _apply(client: TestClient, account: Account, path: str, allocations: dict[int, str]) -> Any:
    body = {"allocations": [{"bill_id": i, "amount": a} for i, a in allocations.items()]}
    return client.post(f"{path}/apply", json=body, headers=account.headers)


def test_vendor_credits(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    globex = _vendor(client, ada)
    bill = _bill(client, ada, globex, "100")
    credit = _bill(client, ada, globex, "30", kind="vendor_credit")
    assert (credit["kind"], credit["number"], credit["balance"]) == ("vendor_credit", 1, "30.0000")

    entry = client.get(f"{ENTRIES}/{credit['journal_entry_id']}", headers=ada.headers).json()
    assert entry["description"] == "Vendor credit VC-0001 from Globex"
    assert [(row["account_code"], row["debit"], row["credit"]) for row in entry["lines"]] == [
        ("2000", "30.0000", "0.0000"),
        ("6300", "0.0000", "30.0000"),
    ]
    assert _balances(client, ada) == {"2000": "-70.0000", "6300": "70.0000"}
    assert client.get(VENDORS, headers=ada.headers).json()[0]["balance"] == "70.0000"

    credit_path, bill_path = f"{BILLS}/{credit['id']}", f"{BILLS}/{bill['id']}"
    assert _apply(client, ada, credit_path, {bill["id"]: "30.01"}).status_code == 409
    applied = _apply(client, ada, credit_path, {bill["id"]: "30"})
    assert (applied.status_code, applied.json()["balance"]) == (200, "0.0000")
    settled = client.get(bill_path, headers=ada.headers).json()
    assert (settled["amount_credited"], settled["balance"]) == ("30.0000", "70.0000")
    void = {"entry_date": MARCH_10}
    assert client.post(f"{credit_path}/void", json=void, headers=ada.headers).status_code == 409
    assert client.post(f"{bill_path}/void", json=void, headers=ada.headers).status_code == 409

    removed = client.post(
        f"{credit_path}/unapply", json={"bill_id": bill["id"]}, headers=ada.headers
    )
    assert (removed.status_code, removed.json()["balance"]) == (200, "30.0000")
    assert client.post(f"{credit_path}/void", json=void, headers=ada.headers).status_code == 200
    assert _balances(client, ada) == {"2000": "-100.0000", "6300": "100.0000"}


def test_prepayments_to_vendors(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    globex = _vendor(client, ada)
    # 150 is paid before any bill arrives.
    payment = _pay(client, ada, globex, {}, amount="150").json()
    assert payment["unallocated"] == "150.0000"
    assert _balances(client, ada) == {"1010": "-150.0000", "2000": "150.0000"}
    assert client.get(VENDORS, headers=ada.headers).json()[0]["balance"] == "-150.0000"

    bill = _bill(client, ada, globex, "100")
    path = f"{PAYMENTS}/{payment['id']}"
    assert _apply(client, ada, path, {bill["id"]: "100.01"}).status_code == 409
    applied = _apply(client, ada, path, {bill["id"]: "100"})
    assert (applied.status_code, applied.json()["unallocated"]) == (200, "50.0000")
    assert client.get(f"{BILLS}/{bill['id']}", headers=ada.headers).json()["balance"] == "0.0000"

    report = client.get(AGED, params={"as_of": f"{YEAR}-12-31"}, headers=ada.headers).json()
    assert [(r["credit"], r["total"]) for r in report["rows"]] == [("50.0000", "-50.0000")]
    assert _balances(client, ada)["2000"] == "50.0000"


# --- Aged payables ----------------------------------------------------------------


def test_aged_payables(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    globex = _vendor(client, ada, payment_terms_days=30)
    initech = _vendor(client, ada, "Initech", payment_terms_days=0)
    # Due 31 January, 2 March and 10 June.
    january = _bill(client, ada, globex, "100", on=f"{YEAR}-01-01")
    _bill(client, ada, globex, "200", on=f"{YEAR}-01-31")
    _bill(client, ada, globex, "400", on=f"{YEAR}-05-11")
    _bill(client, ada, initech, "50", on=f"{YEAR}-02-01")
    _pay(client, ada, globex, {january["id"]: "60"}, on=f"{YEAR}-02-10")
    voided = _bill(client, ada, initech, "999", on=f"{YEAR}-02-01")
    client.post(
        f"{BILLS}/{voided['id']}/void", json={"entry_date": f"{YEAR}-02-02"}, headers=ada.headers
    )
    client.post(BILLS, json=_bill_body(client, ada, initech, "777"), headers=ada.headers)

    def report(as_of: str) -> Any:
        return client.get(AGED, params={"as_of": as_of}, headers=ada.headers).json()

    def amounts(row: dict[str, Any]) -> list[str]:
        keys = ("current", "days_1_30", "days_31_60", "days_61_90", "over_90", "total")
        return [row[key].removesuffix(".0000") for key in keys]

    # 31 May: January bill (40 left) is 120 days late, the next is 90 days late,
    # the May one is not due yet, and Initech's is 119 days late.
    may = report(f"{YEAR}-05-31")
    assert [row["vendor_name"] for row in may["rows"]] == ["Globex", "Initech"]
    assert amounts(may["rows"][0]) == ["400", "0", "0", "200", "40", "640"]
    assert amounts(may["rows"][1]) == ["0", "0", "0", "0", "50", "50"]
    assert amounts(may["totals"]) == ["400", "0", "0", "200", "90", "690"]

    # 5 February: the payment of 10 February has not happened yet.
    february = report(f"{YEAR}-02-05")
    assert amounts(february["rows"][0]) == ["200", "100", "0", "0", "0", "300"]
    assert amounts(february["rows"][1]) == ["0", "50", "0", "0", "0", "50"]

    assert report(f"{YEAR - 1}-12-31")["rows"] == []
    # The report agrees with the payables account in the ledger.
    assert _balances(client, ada)["2000"] == "-690.0000"


# --- Roles, isolation and rounding ---------------------------------------------------


def test_sales_roles(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    viewer = _member(client, ada, "vera@example.com", "viewer")
    clerk = _member(client, ada, "chen@example.com", "clerk")
    vendor_id = _vendor(client, ada)
    bill = _bill(client, ada, vendor_id)
    void = {"entry_date": MARCH_10}

    assert client.get(BILLS, headers=viewer.headers).status_code == 200
    assert client.get(AGED, headers=viewer.headers).status_code == 200
    assert client.post(VENDORS, json={"name": "New"}, headers=viewer.headers).status_code == 403
    draft_body = _bill_body(client, ada, vendor_id)
    assert client.post(BILLS, json=draft_body, headers=viewer.headers).status_code == 403

    # A clerk prepares drafts and vendors; an accountant posts, voids and takes payments.
    assert client.post(VENDORS, json={"name": "New"}, headers=clerk.headers).status_code == 201
    draft = client.post(BILLS, json=draft_body, headers=clerk.headers)
    assert draft.status_code == 201
    post_now = client.post(BILLS, json={**draft_body, "post": True}, headers=clerk.headers)
    assert post_now.status_code == 403
    draft_path = f"{BILLS}/{draft.json()['id']}"
    assert client.post(f"{draft_path}/post", headers=clerk.headers).status_code == 403
    assert _pay(client, clerk, vendor_id, {bill["id"]: "10"}).status_code == 403
    refused = client.post(f"{BILLS}/{bill['id']}/void", json=void, headers=clerk.headers)
    assert refused.status_code == 403
    rate = {"name": "VAT", "rate": "20", "account_id": _codes(client, ada)["2100"]}
    assert client.post(TAX_RATES, json=rate, headers=clerk.headers).status_code == 403


def test_sales_data_stays_in_its_organisation(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    bob = register(client, "bob@example.com", "Bob & Co")
    vendor_id = _vendor(client, ada)
    bill = _bill(client, ada, vendor_id)
    payment = _pay(client, ada, vendor_id, {bill["id"]: "10"}).json()

    assert client.get(VENDORS, headers=bob.headers).json() == []
    assert client.get(BILLS, headers=bob.headers).json()["total"] == 0
    assert client.get(f"{BILLS}/{bill['id']}", headers=bob.headers).status_code == 404
    assert client.get(f"{PAYMENTS}/{payment['id']}", headers=bob.headers).status_code == 404
    assert client.get(AGED, headers=bob.headers).json()["rows"] == []
    # Bob cannot bill Ada's vendor, nor pay her bill.
    body = _bill_body(client, bob, vendor_id)
    assert client.post(BILLS, json=body, headers=bob.headers).status_code == 404
    own = _vendor(client, bob, "Own vendor")
    assert _pay(client, bob, own, {bill["id"]: "10"}).status_code == 422
    # Each organisation numbers its own bills.
    assert _bill(client, bob, own)["number"] == 1


def test_a_vendor_invoice_number_is_posted_only_once(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    globex = _vendor(client, ada)
    initech = _vendor(client, ada, "Initech")
    first = _bill(client, ada, globex, reference="GX-1001")

    again = _bill_body(client, ada, globex, reference="GX-1001", post=True)
    refused = client.post(BILLS, json=again, headers=ada.headers)
    assert refused.status_code == 409
    assert "already posted as BILL-0001" in refused.json()["detail"]
    # It can be kept as a draft, and another vendor may use the same number.
    draft = client.post(BILLS, json={**again, "post": False}, headers=ada.headers)
    assert draft.status_code == 201
    assert _bill(client, ada, initech, reference="GX-1001")["number"] == 2

    # Once the first bill is void, the number can be entered again.
    void = {"entry_date": MARCH_10}
    client.post(f"{BILLS}/{first['id']}/void", json=void, headers=ada.headers)
    posted = client.post(f"{BILLS}/{draft.json()['id']}/post", headers=ada.headers)
    assert (posted.status_code, posted.json()["number"]) == (200, 3)
