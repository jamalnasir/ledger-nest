"""Sales: customers, tax rates, invoices, payments received and aged receivables."""

from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core import mail
from app.core.db import utcnow
from app.ledger.documents import money_places, round_money
from app.worker import send_email_task
from tests.helpers import Account, register
from tests.test_ledger import ENTRIES, _codes, _member, _period_id

YEAR = utcnow().year
CUSTOMERS = "/api/v1/sales/customers"
TAX_RATES = "/api/v1/sales/tax-rates"
SETTINGS = "/api/v1/sales/settings"
INVOICES = "/api/v1/sales/invoices"
PAYMENTS = "/api/v1/sales/payments"
AGED = "/api/v1/sales/aged-receivables"
TRIAL_BALANCE = "/api/v1/ledger/trial-balance"
MARCH_10 = f"{YEAR}-03-10"


def _customer(client: TestClient, account: Account, name: str = "Globex", **extra: Any) -> int:
    response = client.post(CUSTOMERS, json={"name": name, **extra}, headers=account.headers)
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


def _invoice_body(
    client: TestClient,
    account: Account,
    customer_id: int,
    amount: str = "100",
    *,
    on: str = MARCH_10,
    **extra: Any,
) -> dict[str, Any]:
    return {
        "customer_id": customer_id,
        "invoice_date": on,
        "lines": [
            {
                "description": "Consulting",
                "unit_price": amount,
                "account_id": _codes(client, account)["4000"],
            }
        ],
        **extra,
    }


def _invoice(
    client: TestClient, account: Account, customer_id: int, *args: Any, **kwargs: Any
) -> Any:
    """A posted invoice."""
    body = _invoice_body(client, account, customer_id, *args, post=True, **kwargs)
    response = client.post(INVOICES, json=body, headers=account.headers)
    assert response.status_code == 201, response.text
    return response.json()


def _pay(
    client: TestClient,
    account: Account,
    customer_id: int,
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
            "customer_id": customer_id,
            "payment_date": on,
            "amount": total,
            "deposit_account_id": _codes(client, account)["1010"],
            "allocations": [
                {"invoice_id": invoice_id, "amount": value}
                for invoice_id, value in allocations.items()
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


# --- Customers and settings ----------------------------------------------------------


def test_customers(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    customer_id = _customer(client, ada, email="ap@globex.example", payment_terms_days=14)

    duplicate = client.post(CUSTOMERS, json={"name": "Globex"}, headers=ada.headers)
    assert duplicate.status_code == 409

    updated = client.put(
        f"{CUSTOMERS}/{customer_id}",
        json={"name": "Globex Corp", "payment_terms_days": 45, "is_active": False},
        headers=ada.headers,
    )
    assert updated.status_code == 200
    assert updated.json()["email"] is None
    listed = client.get(CUSTOMERS, headers=ada.headers).json()
    assert [(c["name"], c["payment_terms_days"], c["is_active"], c["balance"]) for c in listed] == [
        ("Globex Corp", 45, False, "0.0000")
    ]

    # An inactive customer gets no new invoices.
    refused = client.post(
        INVOICES, json=_invoice_body(client, ada, customer_id), headers=ada.headers
    )
    assert refused.status_code == 409

    assert client.delete(f"{CUSTOMERS}/{customer_id}", headers=ada.headers).status_code == 204
    assert client.get(CUSTOMERS, headers=ada.headers).json() == []


def test_a_customer_with_invoices_cannot_be_deleted(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    customer_id = _customer(client, ada)
    client.post(INVOICES, json=_invoice_body(client, ada, customer_id), headers=ada.headers)
    assert client.delete(f"{CUSTOMERS}/{customer_id}", headers=ada.headers).status_code == 409


def test_tax_rates_and_settings(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)
    rate_id = _tax_rate(client, ada)

    not_a_liability = client.post(
        TAX_RATES,
        json={"name": "Wrong", "rate": "5", "account_id": codes["4000"]},
        headers=ada.headers,
    )
    assert not_a_liability.status_code == 422
    too_high = client.post(
        TAX_RATES,
        json={"name": "Too high", "rate": "101", "account_id": codes["2100"]},
        headers=ada.headers,
    )
    assert too_high.status_code == 422

    changed = client.put(
        f"{TAX_RATES}/{rate_id}",
        json={"name": "VAT", "rate": "20", "account_id": codes["2100"], "is_active": False},
        headers=ada.headers,
    )
    assert (changed.json()["name"], changed.json()["rate"]) == ("VAT", "20.0000")
    assert client.delete(f"{TAX_RATES}/{rate_id}", headers=ada.headers).status_code == 204

    # The default chart's receivables account is used until another one is chosen.
    assert client.get(SETTINGS, headers=ada.headers).json() == {
        "receivable_account_id": codes["1100"]
    }
    wrong_type = client.put(
        SETTINGS, json={"receivable_account_id": codes["2000"]}, headers=ada.headers
    )
    assert wrong_type.status_code == 422
    chosen = client.put(
        SETTINGS, json={"receivable_account_id": codes["1300"]}, headers=ada.headers
    )
    assert chosen.json() == {"receivable_account_id": codes["1300"]}

    invoice = _invoice(client, ada, _customer(client, ada))
    entry = client.get(f"{ENTRIES}/{invoice['journal_entry_id']}", headers=ada.headers).json()
    assert entry["lines"][0]["account_code"] == "1300"


# --- Invoices ------------------------------------------------------------------------


def test_draft_invoice_totals_edit_and_delete(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)
    customer_id = _customer(client, ada, payment_terms_days=14)
    body: dict[str, Any] = {
        "customer_id": customer_id,
        "invoice_date": MARCH_10,
        "reference": "PO-77",
        "lines": [
            {
                "description": "Widgets",
                "quantity": "3",
                "unit_price": "19.99",
                "account_id": codes["4000"],
                "tax_rate_id": _tax_rate(client, ada),
            },
            {"description": "Delivery", "unit_price": "100", "account_id": codes["4100"]},
        ],
    }
    created = client.post(INVOICES, json=body, headers=ada.headers)
    assert created.status_code == 201, created.text
    invoice = created.json()
    assert (invoice["status"], invoice["number"]) == ("draft", None)
    assert invoice["due_date"] == f"{YEAR}-03-24"
    # Tax is 10% of 59.97 = 5.997, rounded to 6.00.
    assert [(line["amount"], line["tax_amount"]) for line in invoice["lines"]] == [
        ("59.9700", "6.0000"),
        ("100.0000", "0.0000"),
    ]
    assert (invoice["subtotal"], invoice["tax_total"], invoice["total"]) == (
        "159.9700",
        "6.0000",
        "165.9700",
    )
    assert invoice["balance"] == "0.0000"  # nothing is owed on a draft

    path = f"{INVOICES}/{invoice['id']}"
    body["lines"] = body["lines"][1:]
    body["due_date"] = f"{YEAR}-04-30"
    edited = client.put(path, json=body, headers=ada.headers).json()
    assert (edited["total"], edited["due_date"]) == ("100.0000", f"{YEAR}-04-30")
    assert len(edited["lines"]) == 1

    body["due_date"] = f"{YEAR}-03-01"
    assert client.put(path, json=body, headers=ada.headers).status_code == 422
    body["due_date"] = None
    body["lines"][0]["account_id"] = codes["6100"]  # an expense account
    assert client.put(path, json=body, headers=ada.headers).status_code == 422

    assert client.delete(path, headers=ada.headers).status_code == 204
    assert client.get(path, headers=ada.headers).status_code == 404
    # A draft posts nothing to the ledger.
    assert _balances(client, ada) == {}


def test_posting_an_invoice_posts_a_journal_entry(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    customer_id = _customer(client, ada)
    body = _invoice_body(client, ada, customer_id, "200")
    body["lines"][0]["tax_rate_id"] = _tax_rate(client, ada)
    draft = client.post(INVOICES, json=body, headers=ada.headers).json()
    path = f"{INVOICES}/{draft['id']}"

    posted = client.post(f"{path}/post", headers=ada.headers)
    assert posted.status_code == 200, posted.text
    invoice = posted.json()
    assert (invoice["status"], invoice["number"]) == ("posted", 1)
    assert (invoice["total"], invoice["amount_paid"], invoice["balance"]) == (
        "220.0000",
        "0.0000",
        "220.0000",
    )

    entry = client.get(f"{ENTRIES}/{invoice['journal_entry_id']}", headers=ada.headers).json()
    assert entry["description"] == "Invoice INV-0001 to Globex"
    assert (entry["source_type"], entry["source_id"]) == ("invoice", invoice["id"])
    assert [(row["account_code"], row["debit"], row["credit"]) for row in entry["lines"]] == [
        ("1100", "220.0000", "0.0000"),
        ("4000", "0.0000", "200.0000"),
        ("2100", "0.0000", "20.0000"),
    ]
    assert _balances(client, ada) == {"1100": "220.0000", "2100": "-20.0000", "4000": "-200.0000"}

    # A posted invoice cannot be changed, deleted or posted again.
    assert client.put(path, json=body, headers=ada.headers).status_code == 409
    assert client.delete(path, headers=ada.headers).status_code == 409
    assert client.post(f"{path}/post", headers=ada.headers).status_code == 409
    # Its journal entry is undone by voiding the invoice, not by reversing the entry.
    reverse = client.post(
        f"{ENTRIES}/{entry['id']}/reverse", json={"entry_date": MARCH_10}, headers=ada.headers
    )
    assert reverse.status_code == 409
    assert "invoice" in reverse.json()["detail"]

    assert _invoice(client, ada, customer_id)["number"] == 2
    listed = client.get(INVOICES, params={"status": "posted"}, headers=ada.headers).json()
    assert (listed["total"], [i["number"] for i in listed["items"]]) == (2, [2, 1])
    assert client.get(CUSTOMERS, headers=ada.headers).json()[0]["balance"] == "320.0000"


def test_an_invoice_that_cannot_be_posted_keeps_its_number_free(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    customer_id = _customer(client, ada)
    closed = client.post(
        f"/api/v1/ledger/periods/{_period_id(client, ada, 2)}/close", headers=ada.headers
    )
    assert closed.status_code == 200

    body = _invoice_body(client, ada, customer_id, on=f"{YEAR}-02-10", post=True)
    refused = client.post(INVOICES, json=body, headers=ada.headers)
    assert refused.status_code == 409
    assert client.get(INVOICES, headers=ada.headers).json()["total"] == 0

    zero = _invoice_body(client, ada, customer_id, "0", post=True)
    assert client.post(INVOICES, json=zero, headers=ada.headers).status_code == 422

    assert _invoice(client, ada, customer_id)["number"] == 1


# --- Payments ------------------------------------------------------------------------


def test_payments_reduce_what_is_owed(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    customer_id = _customer(client, ada)
    first = _invoice(client, ada, customer_id, "100")
    second = _invoice(client, ada, customer_id, "250")

    paid = _pay(client, ada, customer_id, {first["id"]: "100", second["id"]: "50"}, reference="BT1")
    assert paid.status_code == 201, paid.text
    payment = paid.json()
    assert (payment["number"], payment["status"], payment["amount"]) == (1, "posted", "150.0000")
    assert [(a["invoice_number"], a["amount"]) for a in payment["allocations"]] == [
        (1, "100.0000"),
        (2, "50.0000"),
    ]

    entry = client.get(f"{ENTRIES}/{payment['journal_entry_id']}", headers=ada.headers).json()
    assert entry["description"] == "Payment PAY-0001 from Globex"
    assert entry["source_type"] == "customer_payment"
    assert [(row["account_code"], row["debit"], row["credit"]) for row in entry["lines"]] == [
        ("1010", "150.0000", "0.0000"),
        ("1100", "0.0000", "150.0000"),
    ]
    assert _balances(client, ada) == {
        "1010": "150.0000",
        "1100": "200.0000",
        "4000": "-350.0000",
    }

    invoices = {
        i["number"]: (i["amount_paid"], i["balance"])
        for i in client.get(INVOICES, headers=ada.headers).json()["items"]
    }
    assert invoices == {1: ("100.0000", "0.0000"), 2: ("50.0000", "200.0000")}
    detail = client.get(f"{INVOICES}/{second['id']}", headers=ada.headers).json()
    assert [(p["number"], p["amount"]) for p in detail["payments"]] == [(1, "50.0000")]
    open_invoices = client.get(
        f"{CUSTOMERS}/{customer_id}/open-invoices", headers=ada.headers
    ).json()
    assert [(i["number"], i["balance"]) for i in open_invoices] == [(2, "200.0000")]
    assert client.get(CUSTOMERS, headers=ada.headers).json()[0]["balance"] == "200.0000"
    assert client.get(PAYMENTS, headers=ada.headers).json()["total"] == 1


def test_payment_rules(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)
    globex = _customer(client, ada)
    initech = _customer(client, ada, "Initech")
    invoice = _invoice(client, ada, globex, "100")
    other = _invoice(client, ada, initech, "100")
    draft = client.post(
        INVOICES, json=_invoice_body(client, ada, globex), headers=ada.headers
    ).json()

    too_much = _pay(client, ada, globex, {invoice["id"]: "100.01"})
    assert too_much.status_code == 409
    assert "100.00 left to pay" in too_much.json()["detail"]
    # The amounts against invoices cannot add up to more than the payment.
    assert _pay(client, ada, globex, {invoice["id"]: "60"}, amount="50").status_code == 422
    assert _pay(client, ada, globex, {other["id"]: "10"}).status_code == 422
    assert _pay(client, ada, globex, {draft["id"]: "10"}).status_code == 409
    into_income = _pay(client, ada, globex, {invoice["id"]: "10"}, deposit_account_id=codes["4000"])
    assert into_income.status_code == 422
    into_receivables = _pay(
        client, ada, globex, {invoice["id"]: "10"}, deposit_account_id=codes["1100"]
    )
    assert into_receivables.status_code == 422
    assert client.get(PAYMENTS, headers=ada.headers).json()["total"] == 0

    assert _pay(client, ada, globex, {invoice["id"]: "70"}).status_code == 201
    assert _pay(client, ada, globex, {invoice["id"]: "30.01"}).status_code == 409
    assert _pay(client, ada, globex, {invoice["id"]: "30"}).json()["number"] == 2


def test_a_repeated_payment_request_records_one_payment(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    customer_id = _customer(client, ada)
    invoice = _invoice(client, ada, customer_id, "100")
    key = {"Idempotency-Key": "payment-1"}

    first = _pay(client, ada, customer_id, {invoice["id"]: "40"}, headers=key)
    again = _pay(client, ada, customer_id, {invoice["id"]: "40"}, headers=key)
    assert (first.status_code, again.status_code) == (201, 200)
    assert again.json()["id"] == first.json()["id"]
    different = _pay(client, ada, customer_id, {invoice["id"]: "41"}, headers=key)
    assert different.status_code == 422
    assert client.get(PAYMENTS, headers=ada.headers).json()["total"] == 1


def test_voiding_a_payment_and_an_invoice(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    customer_id = _customer(client, ada)
    invoice = _invoice(client, ada, customer_id, "100")
    payment = _pay(client, ada, customer_id, {invoice["id"]: "100"}).json()
    invoice_path, payment_path = f"{INVOICES}/{invoice['id']}", f"{PAYMENTS}/{payment['id']}"
    void = {"entry_date": f"{YEAR}-03-15"}

    # A paid invoice cannot be voided.
    assert client.post(f"{invoice_path}/void", json=void, headers=ada.headers).status_code == 409

    voided = client.post(f"{payment_path}/void", json=void, headers=ada.headers)
    assert voided.status_code == 200, voided.text
    assert voided.json()["status"] == "void"
    assert client.post(f"{payment_path}/void", json=void, headers=ada.headers).status_code == 409
    owed = client.get(invoice_path, headers=ada.headers).json()
    assert (owed["amount_paid"], owed["balance"], owed["payments"]) == ("0.0000", "100.0000", [])
    assert _balances(client, ada) == {"1010": "0.0000", "1100": "100.0000", "4000": "-100.0000"}

    gone = client.post(f"{invoice_path}/void", json=void, headers=ada.headers)
    assert gone.status_code == 200, gone.text
    assert (gone.json()["status"], gone.json()["balance"]) == ("void", "0.0000")
    assert client.post(f"{invoice_path}/void", json=void, headers=ada.headers).status_code == 409
    assert _pay(client, ada, customer_id, {invoice["id"]: "10"}).status_code == 409
    assert set(_balances(client, ada).values()) == {"0.0000"}
    assert client.get(CUSTOMERS, headers=ada.headers).json()[0]["balance"] == "0.0000"

    # The number of a void invoice is not used again.
    assert _invoice(client, ada, customer_id)["number"] == 2
    entries = client.get(ENTRIES, headers=ada.headers).json()["items"]
    voids = [e["description"] for e in entries if e["reverses_id"] is not None]
    assert sorted(voids) == ["Void of invoice INV-0001", "Void of payment PAY-0001"]


# --- Credit notes and money on account -----------------------------------------------


def _credit_note(client: TestClient, account: Account, customer_id: int, amount: str) -> Any:
    """A posted credit note."""
    return _invoice(client, account, customer_id, amount, kind="credit_note")


def _apply(client: TestClient, account: Account, path: str, allocations: dict[int, str]) -> Any:
    body = {"allocations": [{"invoice_id": i, "amount": a} for i, a in allocations.items()]}
    return client.post(f"{path}/apply", json=body, headers=account.headers)


def test_credit_notes(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    globex = _customer(client, ada)
    invoice = _invoice(client, ada, globex, "100")
    note = _credit_note(client, ada, globex, "30")
    assert (note["kind"], note["number"], note["balance"]) == ("credit_note", 1, "30.0000")
    assert note["due_date"] == note["invoice_date"]

    # The entry is an invoice the other way round, and credit notes have their own numbers.
    entry = client.get(f"{ENTRIES}/{note['journal_entry_id']}", headers=ada.headers).json()
    assert entry["description"] == "Credit note CN-0001 to Globex"
    assert [(row["account_code"], row["debit"], row["credit"]) for row in entry["lines"]] == [
        ("1100", "0.0000", "30.0000"),
        ("4000", "30.0000", "0.0000"),
    ]
    assert _balances(client, ada) == {"1100": "70.0000", "4000": "-70.0000"}
    assert client.get(CUSTOMERS, headers=ada.headers).json()[0]["balance"] == "70.0000"
    listed = client.get(INVOICES, params={"kind": "credit_note"}, headers=ada.headers).json()
    assert [(i["kind"], i["number"]) for i in listed["items"]] == [("credit_note", 1)]

    note_path, invoice_path = f"{INVOICES}/{note['id']}", f"{INVOICES}/{invoice['id']}"
    # The invoice is still owed in full until the credit is applied to it.
    assert client.get(invoice_path, headers=ada.headers).json()["balance"] == "100.0000"
    assert _apply(client, ada, note_path, {invoice["id"]: "30.01"}).status_code == 409
    assert _apply(client, ada, invoice_path, {invoice["id"]: "10"}).status_code == 409
    applied = _apply(client, ada, note_path, {invoice["id"]: "20"})
    assert applied.status_code == 200, applied.text
    assert (applied.json()["amount_credited"], applied.json()["balance"]) == ("20.0000", "10.0000")
    assert _apply(client, ada, note_path, {invoice["id"]: "10"}).json()["balance"] == "0.0000"

    settled = client.get(invoice_path, headers=ada.headers).json()
    assert (settled["amount_credited"], settled["balance"]) == ("30.0000", "70.0000")
    assert [(c["number"], c["amount"]) for c in settled["credits"]] == [(1, "30.0000")]
    # Only what is left can be paid, and neither document can be voided while linked.
    assert _pay(client, ada, globex, {invoice["id"]: "70.01"}).status_code == 409
    void = {"entry_date": MARCH_10}
    assert client.post(f"{note_path}/void", json=void, headers=ada.headers).status_code == 409
    assert client.post(f"{invoice_path}/void", json=void, headers=ada.headers).status_code == 409

    removed = client.post(
        f"{note_path}/unapply", json={"invoice_id": invoice["id"]}, headers=ada.headers
    )
    assert (removed.status_code, removed.json()["balance"]) == (200, "30.0000")
    assert client.get(invoice_path, headers=ada.headers).json()["balance"] == "100.0000"
    voided = client.post(f"{note_path}/void", json=void, headers=ada.headers)
    assert (voided.status_code, voided.json()["status"]) == (200, "void")
    assert _balances(client, ada) == {"1100": "100.0000", "4000": "-100.0000"}


def test_money_on_account(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    globex = _customer(client, ada)
    first = _invoice(client, ada, globex, "100")

    # 150 arrives for a 100 invoice: 50 stays on the customer's account.
    paid = _pay(client, ada, globex, {first["id"]: "100"}, amount="150")
    assert paid.status_code == 201, paid.text
    payment = paid.json()
    assert (payment["amount"], payment["unallocated"]) == ("150.0000", "50.0000")
    assert _balances(client, ada) == {"1010": "150.0000", "1100": "-50.0000", "4000": "-100.0000"}
    assert client.get(CUSTOMERS, headers=ada.headers).json()[0]["balance"] == "-50.0000"
    # A payment can also be recorded with no invoice at all.
    deposit = _pay(client, ada, globex, {}, amount="25").json()
    assert deposit["unallocated"] == "25.0000"

    second = _invoice(client, ada, globex, "80")
    path = f"{PAYMENTS}/{payment['id']}"
    assert _apply(client, ada, path, {second["id"]: "50.01"}).status_code == 409
    applied = _apply(client, ada, path, {second["id"]: "50"})
    assert applied.status_code == 200, applied.text
    assert applied.json()["unallocated"] == "0.0000"
    second_path = f"{INVOICES}/{second['id']}"
    assert client.get(second_path, headers=ada.headers).json()["balance"] == "30.0000"
    listed = client.get(PAYMENTS, headers=ada.headers).json()["items"]
    assert sorted(p["unallocated"] for p in listed) == ["0.0000", "25.0000"]

    removed = client.post(f"{path}/unapply", json={"invoice_id": second["id"]}, headers=ada.headers)
    assert removed.json()["unallocated"] == "50.0000"
    assert client.get(second_path, headers=ada.headers).json()["balance"] == "80.0000"
    # Applying credit posts nothing: the ledger is as it was after the two payments.
    assert _balances(client, ada)["1100"] == "5.0000"


def test_aged_receivables_show_unapplied_credit(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    globex = _customer(client, ada)
    initech = _customer(client, ada, "Initech")
    invoice = _invoice(client, ada, globex, "100", on=f"{YEAR}-01-01")
    _credit_note(client, ada, globex, "30")  # dated 10 March, not applied
    _pay(client, ada, initech, {}, amount="40", on=f"{YEAR}-02-01")

    def rows(as_of: str) -> dict[str, tuple[str, str]]:
        report = client.get(AGED, params={"as_of": as_of}, headers=ada.headers).json()
        return {r["customer_name"]: (r["credit"], r["total"]) for r in report["rows"]}

    assert rows(f"{YEAR}-01-31") == {"Globex": ("0.0000", "100.0000")}
    assert rows(f"{YEAR}-03-31") == {
        "Globex": ("30.0000", "70.0000"),
        "Initech": ("40.0000", "-40.0000"),
    }
    total = client.get(AGED, params={"as_of": f"{YEAR}-03-31"}, headers=ada.headers).json()
    assert (total["totals"]["credit"], total["totals"]["total"]) == ("70.0000", "30.0000")
    # The report agrees with the receivables account, credit included.
    assert _balances(client, ada)["1100"] == "30.0000"
    assert invoice["balance"] == "100.0000"


# --- Aged receivables ----------------------------------------------------------------


def test_aged_receivables(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    globex = _customer(client, ada, payment_terms_days=30)
    initech = _customer(client, ada, "Initech", payment_terms_days=0)
    # Due 31 January, 2 March and 10 June.
    january = _invoice(client, ada, globex, "100", on=f"{YEAR}-01-01")
    _invoice(client, ada, globex, "200", on=f"{YEAR}-01-31")
    _invoice(client, ada, globex, "400", on=f"{YEAR}-05-11")
    _invoice(client, ada, initech, "50", on=f"{YEAR}-02-01")
    _pay(client, ada, globex, {january["id"]: "60"}, on=f"{YEAR}-02-10")
    voided = _invoice(client, ada, initech, "999", on=f"{YEAR}-02-01")
    client.post(
        f"{INVOICES}/{voided['id']}/void", json={"entry_date": f"{YEAR}-02-02"}, headers=ada.headers
    )
    client.post(INVOICES, json=_invoice_body(client, ada, initech, "777"), headers=ada.headers)

    def report(as_of: str) -> Any:
        return client.get(AGED, params={"as_of": as_of}, headers=ada.headers).json()

    def amounts(row: dict[str, Any]) -> list[str]:
        keys = ("current", "days_1_30", "days_31_60", "days_61_90", "over_90", "total")
        return [row[key].removesuffix(".0000") for key in keys]

    # 31 May: January invoice (40 left) is 120 days late, the next is 90 days late,
    # the May one is not due yet, and Initech's is 119 days late.
    may = report(f"{YEAR}-05-31")
    assert [row["customer_name"] for row in may["rows"]] == ["Globex", "Initech"]
    assert amounts(may["rows"][0]) == ["400", "0", "0", "200", "40", "640"]
    assert amounts(may["rows"][1]) == ["0", "0", "0", "0", "50", "50"]
    assert amounts(may["totals"]) == ["400", "0", "0", "200", "90", "690"]

    # 5 February: the payment of 10 February has not happened yet.
    february = report(f"{YEAR}-02-05")
    assert amounts(february["rows"][0]) == ["200", "100", "0", "0", "0", "300"]
    assert amounts(february["rows"][1]) == ["0", "50", "0", "0", "0", "50"]

    assert report(f"{YEAR - 1}-12-31")["rows"] == []
    # The report agrees with the receivables account in the ledger.
    assert _balances(client, ada)["1100"] == "690.0000"


# --- Roles, isolation and rounding ---------------------------------------------------


def test_sales_roles(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    viewer = _member(client, ada, "vera@example.com", "viewer")
    clerk = _member(client, ada, "chen@example.com", "clerk")
    customer_id = _customer(client, ada)
    invoice = _invoice(client, ada, customer_id)
    void = {"entry_date": MARCH_10}

    assert client.get(INVOICES, headers=viewer.headers).status_code == 200
    assert client.get(AGED, headers=viewer.headers).status_code == 200
    assert client.post(CUSTOMERS, json={"name": "New"}, headers=viewer.headers).status_code == 403
    draft_body = _invoice_body(client, ada, customer_id)
    assert client.post(INVOICES, json=draft_body, headers=viewer.headers).status_code == 403

    # A clerk prepares drafts and customers; an accountant posts, voids and takes payments.
    assert client.post(CUSTOMERS, json={"name": "New"}, headers=clerk.headers).status_code == 201
    draft = client.post(INVOICES, json=draft_body, headers=clerk.headers)
    assert draft.status_code == 201
    post_now = client.post(INVOICES, json={**draft_body, "post": True}, headers=clerk.headers)
    assert post_now.status_code == 403
    draft_path = f"{INVOICES}/{draft.json()['id']}"
    assert client.post(f"{draft_path}/post", headers=clerk.headers).status_code == 403
    assert _pay(client, clerk, customer_id, {invoice["id"]: "10"}).status_code == 403
    refused = client.post(f"{INVOICES}/{invoice['id']}/void", json=void, headers=clerk.headers)
    assert refused.status_code == 403
    rate = {"name": "VAT", "rate": "20", "account_id": _codes(client, ada)["2100"]}
    assert client.post(TAX_RATES, json=rate, headers=clerk.headers).status_code == 403


def test_sales_data_stays_in_its_organisation(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    bob = register(client, "bob@example.com", "Bob & Co")
    customer_id = _customer(client, ada)
    invoice = _invoice(client, ada, customer_id)
    payment = _pay(client, ada, customer_id, {invoice["id"]: "10"}).json()

    assert client.get(CUSTOMERS, headers=bob.headers).json() == []
    assert client.get(INVOICES, headers=bob.headers).json()["total"] == 0
    assert client.get(f"{INVOICES}/{invoice['id']}", headers=bob.headers).status_code == 404
    assert client.get(f"{PAYMENTS}/{payment['id']}", headers=bob.headers).status_code == 404
    assert client.get(AGED, headers=bob.headers).json()["rows"] == []
    # Bob cannot invoice Ada's customer, nor pay her invoice.
    body = _invoice_body(client, bob, customer_id)
    assert client.post(INVOICES, json=body, headers=bob.headers).status_code == 404
    own = _customer(client, bob, "Own customer")
    assert _pay(client, bob, own, {invoice["id"]: "10"}).status_code == 422
    # Each organisation numbers its own invoices.
    assert _invoice(client, bob, own)["number"] == 1


def test_rounding_follows_the_currency() -> None:
    assert (money_places("USD"), money_places("JPY"), money_places("KWD")) == (2, 0, 3)
    assert round_money(Decimal("2.345"), 2) == Decimal("2.35")
    assert round_money(Decimal("2.5"), 0) == Decimal(3)
    assert round_money(Decimal("1.00049"), 3) == Decimal("1.000")


# --- PDF and email -------------------------------------------------------------------


def test_invoice_pdf_and_email(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    viewer = _member(client, ada, "vera@example.com", "viewer")
    globex = _customer(client, ada, email="ap@globex.example", address="1 Main St\nSpringfield")
    body = _invoice_body(client, ada, globex, "1250.50", notes="Thank you. Ünïcode and ₨ too.")
    draft = client.post(INVOICES, json=body, headers=ada.headers).json()
    path = f"{INVOICES}/{draft['id']}"
    mail.outbox.clear()  # the emails that confirm the new accounts' addresses

    pdf = client.get(f"{path}/pdf", headers=viewer.headers)
    assert pdf.status_code == 200
    assert pdf.headers["content-type"] == "application/pdf"
    assert pdf.headers["content-disposition"] == 'attachment; filename="Draft.pdf"'
    assert pdf.content.startswith(b"%PDF-")

    # Only a posted invoice can be sent, and not by a viewer.
    assert client.post(f"{path}/send", json={}, headers=ada.headers).status_code == 409
    client.post(f"{path}/post", headers=ada.headers)
    assert client.post(f"{path}/send", json={}, headers=viewer.headers).status_code == 403
    sent = client.post(f"{path}/send", json={"message": "As agreed."}, headers=ada.headers)
    assert sent.status_code == 200, sent.text
    assert (sent.json()["to"], sent.json()["delivery_configured"]) == ("ap@globex.example", True)
    assert sent.json()["invoice"]["sent_at"] is not None

    (email,) = mail.outbox
    assert (email.to, email.subject) == ("ap@globex.example", "Invoice INV-0001 from Acme Ltd")
    assert "As agreed." in email.body
    assert "invoice INV-0001 for USD 1,250.50" in email.body
    (attachment,) = email.attachments
    assert attachment.filename == "INV-0001.pdf"
    assert attachment.content.startswith(b"%PDF-")

    # Another address can be given; a customer without one needs it.
    elsewhere = client.post(f"{path}/send", json={"to": "boss@globex.example"}, headers=ada.headers)
    assert elsewhere.json()["to"] == "boss@globex.example"
    initech = _customer(client, ada, "Initech")
    other = _invoice(client, ada, initech)
    no_address = client.post(f"{INVOICES}/{other['id']}/send", json={}, headers=ada.headers)
    assert no_address.status_code == 422
    assert len(mail.outbox) == 2


def test_the_worker_task_sends_what_was_queued(monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[mail.Email] = []
    monkeypatch.setattr(mail, "deliver", sent.append)
    email = mail.Email(
        to="a@example.com",
        subject="Hello",
        body="Text",
        attachments=(mail.Attachment("a.pdf", b"%PDF-1.4 \x00\xff"),),
    )
    send_email_task(mail.to_payload(email))
    assert sent == [email]
