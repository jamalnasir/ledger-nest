"""Companies under an organisation: each has its own books."""

from typing import Any

from fastapi.testclient import TestClient

from app.core.db import utcnow
from tests.helpers import Account, register
from tests.test_ledger import ACCOUNTS, ENTRIES, YEARS, _body, _codes, _member, _post

COMPANIES = "/api/v1/organisations/current/companies"
TRIAL_BALANCE = "/api/v1/ledger/trial-balance"
TODAY = utcnow().date()


def _company(client: TestClient, account: Account, name: str, **extra: Any) -> dict[str, Any]:
    response = client.post(COMPANIES, json={"name": name, **extra}, headers=account.headers)
    assert response.status_code == 201, response.text
    return response.json()  # type: ignore[no-any-return]


def test_an_organisation_starts_with_one_company(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    companies = client.get(COMPANIES, headers=ada.headers).json()
    assert [(c["name"], c["base_currency"], c["is_active"]) for c in companies] == [
        ("Acme Ltd", "USD", True)
    ]
    me = client.get("/api/v1/auth/me", headers=ada.bearer).json()
    assert [c["id"] for c in me["organisations"][0]["companies"]] == [companies[0]["id"]]


def test_each_company_has_its_own_books(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    first_id = client.get(COMPANIES, headers=ada.headers).json()[0]["id"]
    second = _company(
        client, ada, "Acme Europe", base_currency="EUR", tax_number="DE123", country="DE"
    )
    assert (second["base_currency"], second["tax_number"], second["country"]) == (
        "EUR",
        "DE123",
        "DE",
    )
    europe = ada.in_company(second["id"])

    # The new company has its own chart of accounts and financial year.
    home_codes, europe_codes = _codes(client, ada), _codes(client, europe)
    assert home_codes.keys() == europe_codes.keys()
    assert not set(home_codes.values()) & set(europe_codes.values())
    assert len(client.get(YEARS, headers=europe.headers).json()) == 1

    # Entries are numbered per company, and each company sees only its own.
    _post(client, ada)
    _post(client, ada)
    in_europe = _post(client, europe, amount="70.00")
    assert in_europe["number"] == 1
    listed = client.get(ENTRIES, headers=europe.headers).json()
    assert (listed["total"], listed["items"][0]["total"]) == (1, "70.0000")
    assert client.get(ENTRIES, headers=ada.headers).json()["total"] == 2
    # Without the header the organisation's first company is used.
    assert client.get(ENTRIES, headers=ada.in_company(first_id).headers).json()["total"] == 2

    balance = client.get(TRIAL_BALANCE, headers=europe.headers).json()
    assert (balance["total_debit"], len(balance["rows"])) == ("70.0000", 2)

    # One company's records cannot be read or used from another.
    entry_path = f"{ENTRIES}/{in_europe['id']}"
    assert client.get(entry_path, headers=europe.headers).status_code == 200
    assert client.get(entry_path, headers=ada.headers).status_code == 404
    foreign_accounts = client.post(ENTRIES, json=_body(home_codes), headers=europe.headers)
    assert foreign_accounts.status_code == 422


def test_sales_and_banking_are_kept_per_company(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    europe = ada.in_company(_company(client, ada, "Acme Europe", base_currency="EUR")["id"])

    def invoice(account: Account) -> Any:
        customer = client.post(
            "/api/v1/sales/customers", json={"name": "Globex"}, headers=account.headers
        )
        assert customer.status_code == 201, customer.text
        body = {
            "customer_id": customer.json()["id"],
            "invoice_date": str(TODAY),
            "post": True,
            "lines": [
                {
                    "description": "Work",
                    "unit_price": "100",
                    "account_id": _codes(client, account)["4000"],
                }
            ],
        }
        return client.post("/api/v1/sales/invoices", json=body, headers=account.headers).json()

    # The same customer name and the same invoice number can exist in both companies.
    home, abroad = invoice(ada), invoice(europe)
    assert (home["number"], abroad["number"]) == (1, 1)
    assert (
        client.get("/api/v1/sales/customers", headers=europe.headers).json()[0]["balance"]
        == "100.0000"
    )
    path = f"/api/v1/sales/invoices/{home['id']}"
    assert client.get(path, headers=europe.headers).status_code == 404
    # A customer of one company cannot be invoiced from the other.
    crossed = {
        "customer_id": home["customer_id"],
        "invoice_date": str(TODAY),
        "lines": [
            {"description": "x", "unit_price": "1", "account_id": _codes(client, europe)["4000"]}
        ],
    }
    assert (
        client.post("/api/v1/sales/invoices", json=crossed, headers=europe.headers).status_code
        == 404
    )

    bank = {"name": "Main", "account_id": _codes(client, europe)["1010"]}
    assert (
        client.post("/api/v1/banking/accounts", json=bank, headers=europe.headers).status_code
        == 201
    )
    assert client.get("/api/v1/banking/accounts", headers=ada.headers).json() == []
    dashboard = client.get("/api/v1/reports/dashboard", headers=europe.headers).json()
    assert dashboard["receivables"] == "100.0000"


def test_company_rules(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    bob = register(client, "bob@example.com", "Bob & Co")
    viewer = _member(client, ada, "vera@example.com", "viewer")
    first = client.get(COMPANIES, headers=ada.headers).json()[0]
    second = _company(client, ada, "Acme Europe", base_currency="EUR")

    new = {"name": "Another"}
    assert client.post(COMPANIES, json=new, headers=viewer.headers).status_code == 403
    assert (
        client.post(COMPANIES, json={"name": "Acme Europe"}, headers=ada.headers).status_code == 409
    )
    # A company of another organisation cannot be named in the header, nor changed.
    assert client.get(ACCOUNTS, headers=bob.in_company(second["id"]).headers).status_code == 403
    path = f"{COMPANIES}/{second['id']}"
    assert client.put(path, json=new, headers=bob.headers).status_code == 404

    # The currency can change until the company has entries.
    changed = client.put(
        path,
        json={"name": "Acme Europe", "base_currency": "GBP", "city": "London"},
        headers=ada.headers,
    )
    assert (changed.json()["base_currency"], changed.json()["city"]) == ("GBP", "London")
    _post(client, ada.in_company(second["id"]))
    fixed = client.put(
        path, json={"name": "Acme Europe", "base_currency": "EUR"}, headers=ada.headers
    )
    assert fixed.status_code == 409

    # A company that is no longer used is hidden and cannot be worked in.
    retired = client.put(
        path,
        json={"name": "Acme Europe", "base_currency": "GBP", "is_active": False},
        headers=ada.headers,
    )
    assert retired.json()["is_active"] is False
    assert client.get(ACCOUNTS, headers=ada.in_company(second["id"]).headers).status_code == 403
    me = client.get("/api/v1/auth/me", headers=ada.bearer).json()
    assert [c["id"] for c in me["organisations"][0]["companies"]] == [first["id"]]
    last = client.put(
        f"{COMPANIES}/{first['id']}",
        json={"name": "Acme Ltd", "is_active": False},
        headers=ada.headers,
    )
    assert last.status_code == 409


# --- Branches and departments --------------------------------------------------------

BRANCHES = "/api/v1/ledger/branches"
DEPARTMENTS = "/api/v1/ledger/departments"
PNL = "/api/v1/ledger/profit-and-loss"


def _tag(client: TestClient, account: Account, path: str, code: str, name: str) -> int:
    response = client.post(path, json={"code": code, "name": name}, headers=account.headers)
    assert response.status_code == 201, response.text
    return int(response.json()["id"])


def test_branches_and_departments_tag_entries(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)
    dubai = _tag(client, ada, BRANCHES, "DXB", "Dubai")
    abu_dhabi = _tag(client, ada, BRANCHES, "AUH", "Abu Dhabi")
    support = _tag(client, ada, DEPARTMENTS, "SUP", "Support")
    assert (
        client.post(
            BRANCHES, json={"code": "DXB", "name": "Again"}, headers=ada.headers
        ).status_code
        == 409
    )

    def sale(amount: str, branch_id: int | None, department_id: int | None = None) -> Any:
        body = {
            "entry_date": str(TODAY),
            "description": "Sale",
            "post": True,
            "lines": [
                {"account_id": codes["1010"], "debit": amount, "branch_id": branch_id},
                {
                    "account_id": codes["4000"],
                    "credit": amount,
                    "branch_id": branch_id,
                    "department_id": department_id,
                },
            ],
        }
        return client.post(ENTRIES, json=body, headers=ada.headers)

    first = sale("100", dubai, support)
    assert first.status_code == 201, first.text
    assert [(l["branch_id"], l["department_id"]) for l in first.json()["lines"]] == [  # noqa: E741
        (dubai, None),
        (dubai, support),
    ]
    assert sale("40", abu_dhabi).status_code == 201
    assert sale("7", None).status_code == 201
    assert sale("1", 999_999).status_code == 422

    def income(**params: Any) -> str:
        whole_year = {"date_from": f"{TODAY.year}-01-01", "date_to": f"{TODAY.year}-12-31"}
        report = client.get(PNL, params={**whole_year, **params}, headers=ada.headers).json()
        return str(report["total_income"])

    assert income() == "147.0000"
    assert income(branch_id=dubai) == "100.0000"
    assert income(branch_id=abu_dhabi) == "40.0000"
    assert income(department_id=support) == "100.0000"
    assert income(branch_id=abu_dhabi, department_id=support) == "0.0000"

    # A reversal carries the same tags, so the branch report goes back to zero.
    client.post(
        f"{ENTRIES}/{first.json()['id']}/reverse",
        json={"entry_date": str(TODAY)},
        headers=ada.headers,
    )
    assert income(branch_id=dubai) == "0.0000"

    # A tag that is in use cannot be deleted, only made inactive; then it takes no new entries.
    assert client.delete(f"{BRANCHES}/{dubai}", headers=ada.headers).status_code == 409
    retired = client.put(
        f"{BRANCHES}/{dubai}",
        json={"code": "DXB", "name": "Dubai", "is_active": False},
        headers=ada.headers,
    )
    assert retired.json()["is_active"] is False
    assert sale("5", dubai).status_code == 422
    assert (
        client.delete(
            f"{DEPARTMENTS}/{_tag(client, ada, DEPARTMENTS, 'X', 'Unused')}", headers=ada.headers
        ).status_code
        == 204
    )


def test_an_invoice_tags_its_journal_entry(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)
    branch = _tag(client, ada, BRANCHES, "DXB", "Dubai")
    department = _tag(client, ada, DEPARTMENTS, "SUP", "Support")
    customer = client.post(
        "/api/v1/sales/customers", json={"name": "Globex"}, headers=ada.headers
    ).json()
    invoice = client.post(
        "/api/v1/sales/invoices",
        json={
            "customer_id": customer["id"],
            "invoice_date": str(TODAY),
            "branch_id": branch,
            "department_id": department,
            "post": True,
            "lines": [{"description": "Work", "unit_price": "250", "account_id": codes["4000"]}],
        },
        headers=ada.headers,
    ).json()
    assert (invoice["branch_id"], invoice["department_id"]) == (branch, department)
    entry = client.get(f"{ENTRIES}/{invoice['journal_entry_id']}", headers=ada.headers).json()
    assert {(line["branch_id"], line["department_id"]) for line in entry["lines"]} == {
        (branch, department)
    }

    vendor = client.post(
        "/api/v1/purchases/vendors", json={"name": "Initech"}, headers=ada.headers
    ).json()
    bill = client.post(
        "/api/v1/purchases/bills",
        json={
            "vendor_id": vendor["id"],
            "bill_date": str(TODAY),
            "department_id": department,
            "post": True,
            "lines": [{"description": "Tools", "unit_price": "90", "account_id": codes["6300"]}],
        },
        headers=ada.headers,
    ).json()
    report = client.get(
        PNL,
        params={
            "date_from": f"{TODAY.year}-01-01",
            "date_to": f"{TODAY.year}-12-31",
            "department_id": department,
        },
        headers=ada.headers,
    ).json()
    assert (report["total_income"], report["total_expenses"]) == ("250.0000", "90.0000")
    assert bill["department_id"] == department

    # A branch of another company cannot be used.
    other = _company(client, ada, "Acme Europe")
    foreign = _tag(client, ada.in_company(other["id"]), BRANCHES, "BER", "Berlin")
    crossed = client.post(
        "/api/v1/sales/invoices",
        json={
            "customer_id": customer["id"],
            "invoice_date": str(TODAY),
            "branch_id": foreign,
            "lines": [{"description": "Work", "unit_price": "1", "account_id": codes["4000"]}],
        },
        headers=ada.headers,
    )
    assert crossed.status_code == 422


# --- Document numbers and opening balances -------------------------------------------

NUMBERING = "/api/v1/ledger/numbering"
OPENING = "/api/v1/ledger/opening-balances"


def test_document_numbers_can_be_set_up(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    clerk = _member(client, ada, "sam@example.com", "accountant")
    codes = _codes(client, ada)
    rows = {row["name"]: row for row in client.get(NUMBERING, headers=ada.headers).json()}
    assert rows["invoice"]["example"] == "INV-0001"
    assert rows["purchase_order"]["prefix"] == "PO"

    change = [{"name": "invoice", "prefix": "SI", "padding": 6, "next_number": 1000}]
    assert client.put(NUMBERING, json=change, headers=clerk.headers).status_code == 403
    updated = client.put(NUMBERING, json=change, headers=ada.headers)
    assert updated.status_code == 200, updated.text
    assert next(r for r in updated.json() if r["name"] == "invoice")["example"] == "SI-001000"
    company = client.get("/api/v1/organisations/current", headers=ada.headers).json()["companies"][
        0
    ]
    assert company["number_formats"]["invoice"] == {"prefix": "SI", "padding": 6}
    assert company["number_formats"]["bill"] == {"prefix": "BILL", "padding": 4}

    customer = client.post(
        "/api/v1/sales/customers", json={"name": "Globex"}, headers=ada.headers
    ).json()
    invoice = client.post(
        "/api/v1/sales/invoices",
        json={
            "customer_id": customer["id"],
            "invoice_date": str(TODAY),
            "post": True,
            "lines": [{"description": "Work", "unit_price": "10", "account_id": codes["4000"]}],
        },
        headers=ada.headers,
    ).json()
    assert invoice["number"] == 1000
    pdf = client.get(f"/api/v1/sales/invoices/{invoice['id']}/pdf", headers=ada.headers)
    assert "SI-001000.pdf" in pdf.headers["content-disposition"]

    # A next number never goes back, and two kinds cannot share a prefix.
    back = [{"name": "invoice", "prefix": "SI", "padding": 6, "next_number": 5}]
    assert client.put(NUMBERING, json=back, headers=ada.headers).status_code == 409
    clash = [{"name": "bill", "prefix": "SI", "padding": 4}]
    assert client.put(NUMBERING, json=clash, headers=ada.headers).status_code == 422
    unknown = [{"name": "payslip", "prefix": "P", "padding": 4}]
    assert client.put(NUMBERING, json=unknown, headers=ada.headers).status_code == 422


def test_opening_balances_post_one_balanced_entry(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)
    assert client.get(OPENING, headers=ada.headers).json()["entry_id"] is None
    body = {
        "as_of": str(TODAY),
        "lines": [
            {"account_id": codes["1010"], "debit": "5000"},
            {"account_id": codes["2000"], "credit": "1200"},
        ],
    }
    posted = client.post(OPENING, json=body, headers=ada.headers)
    assert posted.status_code == 201, posted.text
    entry = client.get(f"{ENTRIES}/{posted.json()['entry_id']}", headers=ada.headers).json()
    assert entry["status"] == "posted"
    # The difference goes to equity.
    assert [(line["debit"], line["credit"]) for line in entry["lines"]] == [
        ("5000.0000", "0.0000"),
        ("0.0000", "1200.0000"),
        ("0.0000", "3800.0000"),
    ]
    accounts = client.get(ACCOUNTS, headers=ada.headers).json()
    equity = next(a for a in accounts if a["name"] == "Opening balance equity")
    assert (equity["code"], equity["type"]) == ("3900", "equity")

    # Once only, until that entry is reversed.
    assert client.post(OPENING, json=body, headers=ada.headers).status_code == 409
    reversal = client.post(
        f"{ENTRIES}/{entry['id']}/reverse", json={"entry_date": str(TODAY)}, headers=ada.headers
    )
    assert reversal.status_code == 201, reversal.text
    assert client.get(OPENING, headers=ada.headers).json()["entry_id"] is None
    assert client.post(OPENING, json=body, headers=ada.headers).status_code == 201
