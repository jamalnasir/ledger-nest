"""Consolidation, revenue recognition, cash forecast, unusual entries, the assistant and
the accountant's workspace.
"""

import calendar
from datetime import timedelta
from typing import Any

from fastapi.testclient import TestClient

from tests.helpers import Account, register
from tests.test_ai import _allow, stand_in  # noqa: F401 (a fixture)
from tests.test_companies import _company
from tests.test_ledger import ENTRIES, TODAY, YEAR, _codes, _member
from tests.test_purchases import _balances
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
        "post": True,
        "lines": [{"description": "Work", "unit_price": amount, "account_id": codes["4000"]}],
        **extra,
    }
    response = client.post(f"{API}/sales/invoices", json=body, headers=who.headers)
    assert response.status_code == 201, response.text
    return response.json()


def _entry(
    client: TestClient,
    who: Account,
    codes: dict[str, int],
    debit: str,
    credit: str,
    amount: str,
    **extra: Any,
) -> Any:
    body = {
        "entry_date": str(TODAY),
        "description": "Entry",
        "post": True,
        "lines": [
            {"account_id": codes[debit], "debit": amount, "credit": "0"},
            {"account_id": codes[credit], "debit": "0", "credit": amount},
        ],
        **extra,
    }
    response = client.post(ENTRIES, json=body, headers=who.headers)
    assert response.status_code == 201, response.text
    return response.json()


def test_companies_are_added_together(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    home = _codes(client, ada)
    europe_id = _company(client, ada, "Acme Europe", base_currency="EUR")["id"]
    europe = ada.in_company(europe_id)
    abroad = _codes(client, europe)
    _entry(client, ada, home, "1010", "4000", "1000")
    _entry(client, europe, abroad, "1010", "4000", "500")
    _entry(client, europe, abroad, "6100", "1010", "100")

    path = f"{API}/insights/consolidation"
    # The other company keeps its books in euros, so a rate is needed.
    assert client.get(path, headers=ada.headers).status_code == 422
    assert client.get(path, params={"rates": "EUR:x"}, headers=ada.headers).status_code == 422
    report = client.get(path, params={"rates": "EUR:2"}, headers=ada.headers)
    assert report.status_code == 200, report.text
    data = report.json()
    assert [(c["name"], c["currency"], c["profit"]) for c in data["companies"]] == [
        ("Acme Ltd", "USD", "1000.0000"),
        ("Acme Europe", "EUR", "800.0000"),
    ]
    rows = {row["code"]: (row["amounts"], row["total"]) for row in data["rows"]}
    assert rows["1010"] == (["1000.0000", "800.0000"], "1800.0000")
    assert rows["4000"] == (["1000.0000", "1000.0000"], "2000.0000")
    assert rows["6100"] == (["0.0000", "200.0000"], "200.0000")
    assert (data["profit"], data["totals"]["asset"]) == ("1800.0000", "1800.0000")
    # One company alone needs no rate.
    alone = client.get(
        path, params={"company_ids": str(data["companies"][0]["id"])}, headers=ada.headers
    )
    assert alone.json()["profit"] == "1000.0000"


def test_income_is_held_back_and_recognised_month_by_month(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    viewer = _member(client, ada, "vera@example.com", "viewer")
    codes = _codes(client, ada)
    headers = ada.headers
    customer = _party(client, ada, "customer")
    invoice = _invoice(client, ada, customer, codes, "1200", invoice_date=f"{YEAR}-01-01")
    body = {
        "invoice_id": invoice["id"],
        "income_account_id": codes["4000"],
        "deferred_account_id": codes["2200"],
        "amount": "1200",
        "start_date": f"{YEAR}-01-01",
        "months": 12,
    }
    schedules = f"{API}/revenue-schedules"
    assert client.post(schedules, json=body, headers=viewer.headers).status_code == 403
    assert (
        client.post(schedules, json={**body, "amount": "1300"}, headers=headers).status_code == 422
    )
    assert (
        client.post(
            schedules, json={**body, "deferred_account_id": codes["1010"]}, headers=headers
        ).status_code
        == 422
    )
    created = client.post(schedules, json=body, headers=headers)
    assert created.status_code == 201, created.text
    assert created.json()["deferred"] == "1200.0000"
    # All of it is already on a schedule.
    assert client.post(schedules, json={**body, "amount": "1"}, headers=headers).status_code == 422
    # Nothing is income yet: it is all a liability.
    assert (_balances(client, ada).get("4000", "0.0000"), _balances(client, ada)["2200"]) == (
        "0.0000",
        "-1200.0000",
    )

    def recognise(month: int) -> Any:
        day = calendar.monthrange(YEAR, month)[1]
        return client.post(
            f"{schedules}/recognise",
            json={"period_end": f"{YEAR}-{month:02d}-{day}"},
            headers=headers,
        )

    assert (
        client.post(
            f"{schedules}/recognise", json={"period_end": f"{YEAR}-01-15"}, headers=headers
        ).status_code
        == 422
    )
    january = recognise(1)
    assert january.status_code == 200, january.text
    assert january.json() == {"period_end": f"{YEAR}-01-31", "schedules": 1, "amount": "100.0000"}
    assert recognise(1).status_code == 409
    # March catches up February too.
    assert recognise(3).json()["amount"] == "200.0000"
    listed = client.get(schedules, headers=viewer.headers).json()[0]
    assert (listed["recognised"], listed["deferred"], listed["recognised_through"]) == (
        "300.0000",
        "900.0000",
        f"{YEAR}-03-31",
    )
    assert (_balances(client, ada)["4000"], _balances(client, ada)["2200"]) == (
        "-300.0000",
        "-900.0000",
    )
    # Ending the schedule recognises the rest.
    ended = client.post(
        f"{schedules}/{listed['id']}/cancel", json={"entry_date": f"{YEAR}-04-01"}, headers=headers
    )
    assert (ended.json()["status"], ended.json()["deferred"]) == ("cancelled", "0.0000")
    assert _balances(client, ada)["4000"] == "-1200.0000"


def test_cash_forecast_late_payers_and_unusual_entries(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)
    headers = ada.headers
    customer = _party(client, ada, "customer")
    vendor = _party(client, ada, "vendor")
    bank = client.post(
        f"{API}/banking/accounts",
        json={"name": "Main", "account_id": codes["1010"]},
        headers=headers,
    )
    assert bank.status_code == 201, bank.text
    _entry(client, ada, codes, "1010", "3000", "5000")
    in_two_weeks = str(TODAY + timedelta(days=14))
    _invoice(client, ada, customer, codes, "800", due_date=in_two_weeks)
    for _ in range(2):
        response = client.post(
            f"{API}/purchases/bills",
            json={
                "vendor_id": vendor,
                "bill_date": str(TODAY),
                "due_date": str(TODAY + timedelta(days=3)),
                "post": True,
                "lines": [
                    {"description": "Paper", "unit_price": "300", "account_id": codes["6300"]}
                ],
            },
            headers=headers,
        )
        assert response.status_code == 201, response.text

    forecast = client.get(f"{API}/insights/forecast", params={"weeks": 4}, headers=headers).json()
    assert forecast["opening_cash"] == "5000.0000"
    assert [(week["inflow"], week["outflow"], week["balance"]) for week in forecast["weeks"]] == [
        ("0.0000", "600.0000", "4400.0000"),
        ("0.0000", "0.0000", "4400.0000"),
        ("800.0000", "0.0000", "5200.0000"),
        ("0.0000", "0.0000", "5200.0000"),
    ]
    assert (forecast["lowest_balance"], forecast["receivables"], forecast["payables"]) == (
        "4400.0000",
        "800.0000",
        "600.0000",
    )
    payers = client.get(f"{API}/insights/late-payers", headers=headers).json()
    assert [(row["customer_name"], row["open"], row["rating"]) for row in payers] == [
        ("Globex", "800.0000", "on_time")
    ]

    found = client.get(f"{API}/insights/anomalies", headers=headers).json()
    kinds = sorted({row["kind"] for row in found})
    # The opening entry is a round amount; the two bills are the same amount in a week.
    assert "round_amount" in kinds and "duplicate_bill" in kinds
    duplicate = next(row for row in found if row["kind"] == "duplicate_bill")
    assert "billed 300.00 twice within a week" in duplicate["detail"]
    # A manual entry straight to receivables is pointed out.
    _entry(client, ada, codes, "1100", "4000", "77")
    found = client.get(f"{API}/insights/anomalies", headers=headers).json()
    control = next(row for row in found if row["kind"] == "control_account")
    assert "1100 Accounts receivable" in control["detail"]


def test_the_assistant_answers_from_the_figures(client: TestClient, stand_in: None) -> None:  # noqa: F811
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)
    client.post(
        f"{API}/banking/accounts",
        json={"name": "Main", "account_id": codes["1010"]},
        headers=ada.headers,
    )
    _entry(client, ada, codes, "1010", "4000", "900")
    question = {"question": "How are we doing?"}
    path = f"{API}/insights/assistant"
    # AI has to be allowed for the company first.
    assert client.post(path, json=question, headers=ada.headers).status_code == 409
    _allow(client, ada)
    assert client.post(path, json={"question": "?"}, headers=ada.headers).status_code == 422
    answer = client.post(path, json=question, headers=ada.headers)
    assert answer.status_code == 200, answer.text
    data = answer.json()
    assert "900.00 in the bank" in data["answer"] and "How are we doing?" in data["answer"]
    assert data["figures_used"] == ["cash_in_bank", "profit_this_year"]
    runs = client.get(f"{API}/ai/runs", headers=ada.headers).json()
    assert runs["items"][0]["task"] == "assistant"


def test_an_accountant_sees_every_client_on_one_screen(client: TestClient) -> None:
    ada = register(client, "ada@example.com", "Acme Ltd")
    codes = _codes(client, ada)
    client.post(
        f"{API}/banking/accounts",
        json={"name": "Main", "account_id": codes["1010"]},
        headers=ada.headers,
    )
    _entry(client, ada, codes, "1010", "3000", "250")
    # An outside accountant with an organisation of their own, invited into Acme.
    sam = _member(client, ada, "sam@books.example", "accountant")
    clients = client.get(f"{API}/accountant/clients", headers=sam.bearer)
    assert clients.status_code == 200, clients.text
    rows = {row["organisation_name"]: row for row in clients.json()}
    assert set(rows) == {"Acme Ltd", "accountant own co"}
    acme = rows["Acme Ltd"]
    assert (acme["role"], acme["cash"], acme["companies"], acme["last_entry_date"]) == (
        "accountant",
        "250.0000",
        1,
        str(TODAY),
    )
    assert rows["accountant own co"]["cash"] == "0.0000"
    # Ada belongs to one organisation only, and it needs a sign-in.
    assert [
        row["organisation_name"]
        for row in client.get(f"{API}/accountant/clients", headers=ada.bearer).json()
    ] == ["Acme Ltd"]
    assert client.get(f"{API}/accountant/clients").status_code == 401
