"""Invoices, bills and payments in a foreign currency, exchange differences, revaluation."""

from datetime import timedelta
from typing import Any

from fastapi.testclient import TestClient

from tests.helpers import Account, register
from tests.test_everyday import _item
from tests.test_ledger import TODAY, _codes
from tests.test_purchases import _balances
from tests.test_tax import _entry_lines, _party

API = "/api/v1"
VOID = {"entry_date": str(TODAY)}


class Books:
    """An organisation that keeps its books in USD and trades in EUR."""

    def __init__(self, client: TestClient) -> None:
        self.client = client
        self.ada: Account = register(client, "ada@example.com")
        self.codes = _codes(client, self.ada)
        self.customer = _party(client, self.ada, "customer")
        self.vendor = _party(client, self.ada, "vendor")

    def post(self, path: str, body: dict[str, Any]) -> Any:
        return self.client.post(f"{API}{path}", json=body, headers=self.ada.headers)

    def document(self, side: str, amount: str, rate: str | None, **extra: Any) -> Any:
        sales = side == "sales"
        line = {
            "description": "Work",
            "unit_price": amount,
            "account_id": self.codes["4000" if sales else "6300"],
        }
        body = {
            ("customer_id" if sales else "vendor_id"): self.customer if sales else self.vendor,
            ("invoice_date" if sales else "bill_date"): str(TODAY),
            "post": True,
            "currency": "EUR",
            "exchange_rate": rate,
            "lines": [{**line, **extra.pop("line", {})}],
            **extra,
        }
        return self.post("/sales/invoices" if sales else "/purchases/bills", body)

    def pay(
        self, side: str, amount: str, rate: str | None, allocations: dict[int, str], **extra: Any
    ) -> Any:
        sales = side == "sales"
        document = "invoice_id" if sales else "bill_id"
        body = {
            ("customer_id" if sales else "vendor_id"): self.customer if sales else self.vendor,
            "payment_date": str(TODAY),
            "amount": amount,
            ("deposit_account_id" if sales else "payment_account_id"): self.codes["1010"],
            "allocations": [{document: key, "amount": value} for key, value in allocations.items()],
            **({"currency": "EUR", "exchange_rate": rate} if rate else {}),
            **extra,
        }
        return self.post(f"/{side}/payments", body)

    def balance(self, code: str) -> str:
        return _balances(self.client, self.ada).get(code, "0.0000")

    def entry(self, document: dict[str, Any]) -> dict[str, str]:
        return _entry_lines(self.client, self.ada, document["journal_entry_id"])


def test_an_invoice_in_a_foreign_currency_is_paid_at_another_rate(client: TestClient) -> None:
    books = Books(client)
    assert books.document("sales", "1000", None).status_code == 422
    invoice = books.document("sales", "1000", "1.10")
    assert invoice.status_code == 201, invoice.text
    data = invoice.json()
    assert (data["currency"], data["total"], data["base_total"]) == (
        "EUR",
        "1000.0000",
        "1100.0000",
    )
    assert books.entry(data) == {"1100": "1100.00", "4000": "-1100.00"}

    # A payment in the company's own currency cannot settle it.
    assert books.pay("sales", "1000", None, {data["id"]: "1000"}).status_code == 409
    # EUR 400 arrives when the euro is worth 1.20: 480 in the bank for 440 of receivables.
    first = books.pay("sales", "400", "1.20", {data["id"]: "400"})
    assert first.status_code == 201, first.text
    assert books.entry(first.json()) == {"1010": "480.00", "1100": "-480.00"}
    assert (books.balance("1100"), books.balance("6950")) == ("660.0000", "-40.0000")
    aged = client.get(f"{API}/sales/aged-receivables", headers=books.ada.headers).json()
    assert aged["totals"]["total"] == "660.0000"
    open_invoice = client.get(
        f"{API}/sales/invoices/{data['id']}", headers=books.ada.headers
    ).json()
    assert open_invoice["balance"] == "600.0000"  # in euros

    # The rest arrives at 1.00: a loss of 60, and nothing is left in receivables.
    second = books.pay("sales", "700", "1.00", {data["id"]: "600"})
    assert second.status_code == 201, second.text
    assert (books.balance("1100"), books.balance("6950")) == ("-100.0000", "20.0000")
    # EUR 100 of it is credit on the account, held at the payment's rate.
    aged = client.get(f"{API}/sales/aged-receivables", headers=books.ada.headers).json()
    assert (aged["totals"]["credit"], aged["totals"]["total"]) == ("100.0000", "-100.0000")

    # That credit settles a later invoice booked at 1.30: a gain of 100 - 130 = -30 for it.
    later = books.document("sales", "100", "1.30").json()
    path = f"{API}/sales/payments/{second.json()['id']}"
    applied = client.post(
        f"{path}/apply",
        json={"allocations": [{"invoice_id": later["id"], "amount": "100"}]},
        headers=books.ada.headers,
    )
    assert applied.status_code == 200, applied.text
    assert (books.balance("1100"), books.balance("6950")) == ("0.0000", "50.0000")

    # Voiding the payment takes its money and its exchange differences back.
    voided = client.post(f"{path}/void", json=VOID, headers=books.ada.headers)
    assert voided.status_code == 200, voided.text
    assert (books.balance("1100"), books.balance("6950")) == ("790.0000", "-40.0000")
    assert books.balance("1010") == "480.0000"


def test_a_bill_in_a_foreign_currency_and_a_vendor_credit(client: TestClient) -> None:
    books = Books(client)
    bill = books.document("purchases", "500", "1.10").json()
    assert bill["base_total"] == "550.0000"
    assert books.entry(bill) == {"2000": "-550.00", "6300": "550.00"}
    # Paid when the euro is worth less: 500 leaves the bank for 550 of payables, a gain.
    payment = books.pay("purchases", "500", "1.00", {bill["id"]: "500"})
    assert payment.status_code == 201, payment.text
    assert books.entry(payment.json()) == {"2000": "500.00", "1010": "-500.00"}
    assert (books.balance("2000"), books.balance("6950")) == ("0.0000", "-50.0000")
    aged = client.get(f"{API}/purchases/aged-payables", headers=books.ada.headers).json()
    assert aged["totals"]["total"] == "0.0000"

    # A vendor credit booked at 1.20 is put against a bill booked at 1.10.
    second = books.document("purchases", "100", "1.10").json()
    credit = books.document("purchases", "100", "1.20", kind="vendor_credit").json()
    path = f"{API}/purchases/bills/{credit['id']}"
    applied = client.post(
        f"{path}/apply",
        json={"allocations": [{"bill_id": second["id"], "amount": "100"}]},
        headers=books.ada.headers,
    )
    assert applied.status_code == 200, applied.text
    # Payables held -110 and +120; the 10 between them is a loss.
    assert (books.balance("2000"), books.balance("6950")) == ("0.0000", "-40.0000")
    undone = client.post(
        f"{path}/unapply", json={"bill_id": second["id"]}, headers=books.ada.headers
    )
    assert undone.status_code == 200, undone.text
    assert (books.balance("2000"), books.balance("6950")) == ("10.0000", "-50.0000")


def test_stock_bought_in_a_foreign_currency_is_valued_in_the_companys(client: TestClient) -> None:
    books = Books(client)
    widget = _item(
        client,
        books.ada,
        "WIDGET",
        kind="product",
        track_stock=True,
        income_account_id=books.codes["4000"],
    )["id"]
    bill = books.document("purchases", "10", "1.50", line={"item_id": widget, "quantity": "10"})
    assert bill.status_code == 201, bill.text
    assert books.entry(bill.json()) == {"2000": "-150.00", "1200": "150.00"}
    stock = client.get(f"{API}/inventory/stock", headers=books.ada.headers).json()
    assert (stock["total_value"], stock["ledger_value"]) == ("150.0000", "150.0000")
    # Sold for euros: the income is converted, the cost already is in dollars.
    sale = books.document("sales", "30", "2", line={"item_id": widget, "quantity": "4"})
    assert sale.status_code == 201, sale.text
    assert books.entry(sale.json()) == {
        "1100": "240.00",
        "4000": "-240.00",
        "5000": "60.00",
        "1200": "-60.00",
    }


def test_revaluation_restates_what_is_open(client: TestClient) -> None:
    books = Books(client)
    headers = books.ada.headers
    books.document("sales", "1000", "1.10")
    books.document("purchases", "400", "1.10")
    exposure = client.get(f"{API}/currency/exposure", headers=headers).json()
    assert exposure == [
        {
            "currency": "EUR",
            "receivable": "1000.0000",
            "payable": "400.0000",
            "booked": "660.0000",
            "last_rate": "1.1",
        }
    ]
    rate = client.get(f"{API}/currency/rate", params={"currency": "EUR"}, headers=headers).json()
    assert rate["rate"] == "1.1"
    assert (
        client.get(f"{API}/currency/rate", params={"currency": "GBP"}, headers=headers).json()[
            "rate"
        ]
        is None
    )

    def revalue(rates: dict[str, str]) -> Any:
        return books.post("/currency/revaluations", {"as_of": str(TODAY), "rates": rates})

    assert revalue({"GBP": "1.5"}).status_code == 422
    assert revalue({"EUR": "1.10"}).status_code == 409
    # At 1.25 the receivable is worth 150 more and the payable costs 60 more: 90 gained.
    posted = revalue({"EUR": "1.25"})
    assert posted.status_code == 201, posted.text
    data = posted.json()
    assert data["result"] == "90.0000"
    assert _entry_lines(client, books.ada, data["journal_entry_id"]) == {
        "1100": "150.00",
        "2000": "-60.00",
        "6950": "-90.00",
    }
    # It is taken back the next day, so the documents still settle at their own rates.
    tomorrow = str(TODAY + timedelta(days=1))
    today_balances = client.get(
        f"{API}/ledger/trial-balance", params={"as_of": str(TODAY)}, headers=headers
    ).json()
    receivables = next(row for row in today_balances["rows"] if row["code"] == "1100")
    assert receivables["debit"] == "1250.0000"
    later = client.get(
        f"{API}/ledger/trial-balance", params={"as_of": tomorrow}, headers=headers
    ).json()
    assert next(row for row in later["rows"] if row["code"] == "1100")["debit"] == "1100.0000"
    assert client.get(f"{API}/currency/exposure", headers=headers).json()[0]["last_rate"] == "1.25"

    voided = client.post(
        f"{API}/currency/revaluations/{data['id']}/void", json=VOID, headers=headers
    )
    assert voided.status_code == 200, voided.text
    assert voided.json()["status"] == "void"
    assert books.balance("6950") == "0.0000"
