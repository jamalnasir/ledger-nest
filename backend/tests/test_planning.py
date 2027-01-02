"""Budgets, loans, projects with time, and payroll runs."""

from typing import Any

from fastapi.testclient import TestClient

from tests.helpers import register
from tests.test_ledger import TODAY, YEAR, _codes, _member
from tests.test_purchases import _balances
from tests.test_tax import _entry_lines, _party

API = "/api/v1"
VOID = {"entry_date": str(TODAY)}


def test_a_budget_is_compared_with_what_happened(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    viewer = _member(client, ada, "vera@example.com", "viewer")
    codes = _codes(client, ada)
    headers = ada.headers
    year = client.get(f"{API}/ledger/fiscal-years", headers=headers).json()[0]
    created = client.post(
        f"{API}/budgets", json={"name": "Plan", "fiscal_year_id": year["id"]}, headers=headers
    )
    assert created.status_code == 201, created.text
    budget = created.json()
    assert len(budget["periods"]) == 12
    path = f"{API}/budgets/{budget['id']}"
    again = client.post(
        f"{API}/budgets", json={"name": "Plan", "fiscal_year_id": year["id"]}, headers=headers
    )
    assert again.status_code == 409
    assert (
        client.post(
            f"{API}/budgets",
            json={"name": "X", "fiscal_year_id": year["id"]},
            headers=viewer.headers,
        ).status_code
        == 403
    )

    def save(lines: list[dict[str, Any]]) -> Any:
        return client.put(path, json={"name": "Plan", "lines": lines}, headers=headers)

    # Sales of 1000 a month, rent of 300 a month.
    sales = {"account_id": codes["4000"], "amounts": ["1000"] * 12}
    rent = {"account_id": codes["6100"], "amounts": ["300"] * 12}
    assert save([{"account_id": codes["1010"], "amounts": ["1"] * 12}]).status_code == 422
    assert save([{"account_id": codes["4000"], "amounts": ["1"] * 3}]).status_code == 422
    saved = save([sales, rent])
    assert saved.status_code == 200, saved.text
    assert (saved.json()["total_income"], saved.json()["total_expenses"]) == (
        "12000.0000",
        "3600.0000",
    )

    # In January 1500 is sold and 300 of rent is paid.
    customer = _party(client, ada, "customer")
    client.post(
        f"{API}/sales/invoices",
        json={
            "customer_id": customer,
            "invoice_date": f"{YEAR}-01-01",
            "post": True,
            "lines": [{"description": "Work", "unit_price": "1500", "account_id": codes["4000"]}],
        },
        headers=headers,
    )
    client.post(
        f"{API}/purchases/expenses",
        json={
            "expense_date": f"{YEAR}-01-01",
            "paid_from_account_id": codes["1010"],
            "prices_include_tax": False,
            "lines": [{"description": "Rent", "amount": "300", "account_id": codes["6100"]}],
        },
        headers=headers,
    )
    report = client.get(
        f"{path}/report", params={"date_to": f"{YEAR}-01-31"}, headers=viewer.headers
    ).json()
    rows = {
        row["code"]: (row["budget"], row["actual"], row["difference"]) for row in report["rows"]
    }
    assert rows == {
        "4000": ("1000.0000", "1500.0000", "500.0000"),
        "6100": ("300.0000", "300.0000", "0.0000"),
    }
    assert (report["profit_budget"], report["profit_actual"]) == ("700.0000", "1200.0000")
    # Over the whole year the budget is twelve months, the actual still January's.
    whole = client.get(f"{path}/report", headers=headers).json()
    assert (whole["income_budget"], whole["income_actual"]) == ("12000.0000", "1500.0000")
    assert client.delete(path, headers=headers).status_code == 204


def test_a_loan_is_received_and_repaid_in_instalments(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)
    headers = ada.headers
    body = {
        "name": "Van loan",
        "lender": "City Bank",
        "principal": "12000",
        "annual_rate": "12",
        "term_months": 12,
        "start_date": f"{YEAR}-01-01",
        "liability_account_id": codes["2300"],
        "interest_account_id": codes["6600"],
        "deposit_account_id": codes["1010"],
    }
    assert (
        client.post(
            f"{API}/loans", json={**body, "liability_account_id": codes["1010"]}, headers=headers
        ).status_code
        == 422
    )
    created = client.post(f"{API}/loans", json=body, headers=headers)
    assert created.status_code == 201, created.text
    loan = created.json()
    assert _entry_lines(client, ada, loan["receipt_entry_id"]) == {
        "1010": "12000.00",
        "2300": "-12000.00",
    }
    schedule = loan["schedule"]
    # 1% a month on 12000 over a year: 1066.19 a month, 120 of the first is interest.
    assert len(schedule) == 12
    first = schedule[0]
    assert (first["payment"], first["interest"], first["principal"], first["due_date"]) == (
        "1066.1900",
        "120.0000",
        "946.1900",
        f"{YEAR}-02-01",
    )
    assert schedule[-1]["balance"] == "0.0000"
    assert sum(float(row["principal"]) for row in schedule) == 12000.0
    path = f"{API}/loans/{loan['id']}"

    paid = client.post(
        f"{path}/payments",
        json={"payment_date": f"{YEAR}-02-01", "paid_from_account_id": codes["1010"]},
        headers=headers,
    )
    assert paid.status_code == 201, paid.text
    data = paid.json()
    assert (data["outstanding"], data["paid_instalments"], data["next_due"]) == (
        "11053.8100",
        1,
        f"{YEAR}-03-01",
    )
    assert _entry_lines(client, ada, data["schedule"][0]["journal_entry_id"]) == {
        "2300": "946.19",
        "6600": "120.00",
        "1010": "-1066.19",
    }
    # A loan with instalments paid cannot be removed; the last instalment can be voided.
    assert client.post(f"{path}/delete", json=VOID, headers=headers).status_code == 409
    voided = client.post(f"{path}/payments/void-last", json=VOID, headers=headers)
    assert voided.json()["paid_instalments"] == 0
    assert _balances(client, ada)["2300"] == "-12000.0000"
    assert client.post(f"{path}/delete", json=VOID, headers=headers).status_code == 204
    assert _balances(client, ada).get("2300", "0.0000") == "0.0000"
    assert client.get(f"{API}/loans", headers=headers).json() == []

    # Without interest the loan is repaid in equal parts.
    free = client.post(
        f"{API}/loans",
        json={
            **body,
            "name": "Family",
            "annual_rate": "0",
            "principal": "1000",
            "term_months": 3,
            "deposit_account_id": None,
        },
        headers=headers,
    ).json()
    assert free["receipt_entry_id"] is None
    assert [row["principal"] for row in free["schedule"]] == ["333.3300", "333.3300", "333.3400"]


def test_project_time_is_invoiced_and_its_profit_is_shown(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)
    headers = ada.headers
    customer = _party(client, ada, "customer")
    vendor = _party(client, ada, "vendor")
    created = client.post(
        f"{API}/projects",
        json={"code": "WEB", "name": "Website", "customer_id": customer, "hourly_rate": "100"},
        headers=headers,
    )
    assert created.status_code == 201, created.text
    project = created.json()
    path = f"{API}/projects/{project['id']}"
    assert (
        client.post(
            f"{API}/projects", json={"code": "WEB", "name": "Again"}, headers=headers
        ).status_code
        == 409
    )

    def time(hours: str, **extra: Any) -> Any:
        body = {"entry_date": str(TODAY), "person": "Sam", "hours": hours, **extra}
        return client.post(f"{path}/time", json=body, headers=headers)

    assert time("3", description="Design").json()["amount"] == "300.0000"
    assert time("2.5", rate="120").json()["amount"] == "300.0000"
    internal = time("1", billable=False).json()
    assert internal["amount"] == "0.0000"
    figures = client.get(path, headers=headers).json()
    assert (figures["hours"], figures["unbilled_hours"], figures["unbilled_amount"]) == (
        "6.5000",
        "5.5000",
        "600.0000",
    )

    # The unbilled time becomes a draft invoice; posting it is the project's income.
    invoice = client.post(
        f"{path}/invoice-time",
        json={"invoice_date": str(TODAY), "account_id": codes["4000"]},
        headers=headers,
    )
    assert invoice.status_code == 201, invoice.text
    draft = invoice.json()
    assert (draft["total"], draft["project_id"], len(draft["lines"])) == (
        "600.0000",
        project["id"],
        2,
    )
    assert (
        client.post(
            f"{path}/invoice-time",
            json={"invoice_date": str(TODAY), "account_id": codes["4000"]},
            headers=headers,
        ).status_code
        == 409
    )
    assert (
        client.post(f"{API}/sales/invoices/{draft['id']}/post", headers=headers).status_code == 200
    )
    billed = client.get(f"{path}/time", headers=headers).json()
    assert [entry["invoice_id"] for entry in billed] == [None, draft["id"], draft["id"]]
    assert client.delete(f"{path}/time/{billed[1]['id']}", headers=headers).status_code == 409
    assert client.delete(f"{path}/time/{internal['id']}", headers=headers).status_code == 204

    # A bill and an expense for the project are its costs.
    client.post(
        f"{API}/purchases/bills",
        json={
            "vendor_id": vendor,
            "bill_date": str(TODAY),
            "post": True,
            "project_id": project["id"],
            "lines": [{"description": "Hosting", "unit_price": "150", "account_id": codes["6300"]}],
        },
        headers=headers,
    )
    client.post(
        f"{API}/purchases/expenses",
        json={
            "expense_date": str(TODAY),
            "paid_from_account_id": codes["1010"],
            "project_id": project["id"],
            "prices_include_tax": False,
            "lines": [{"description": "Stock photo", "amount": "50", "account_id": codes["6400"]}],
        },
        headers=headers,
    )
    figures = client.get(path, headers=headers).json()
    assert (figures["income"], figures["costs"], figures["profit"], figures["unbilled_amount"]) == (
        "600.0000",
        "200.0000",
        "400.0000",
        "0.0000",
    )
    # A closed project takes no more time or documents, and one in use is not deleted.
    closed = client.put(
        path, json={"code": "WEB", "name": "Website", "status": "closed"}, headers=headers
    )
    assert closed.status_code == 200, closed.text
    assert time("1").status_code == 409
    assert client.delete(path, headers=headers).status_code == 409


def test_a_payroll_run_is_received_checked_and_posted(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    viewer = _member(client, ada, "vera@example.com", "viewer")
    codes = _codes(client, ada)
    headers = ada.headers
    body = {
        "period_start": f"{YEAR}-01-01",
        "period_end": f"{YEAR}-01-31",
        "pay_date": f"{YEAR}-01-31",
        "source": "iHRMS",
        "external_id": "PR-2027-01",
        "lines": [
            {
                "employee_code": "EMP-1",
                "employee_name": "Sam",
                "gross": "3000",
                "deductions": "600",
                "employer_cost": "300",
            },
            {
                "employee_code": "EMP-2",
                "employee_name": "Kim",
                "gross": "2000",
                "deductions": "300",
                "employer_cost": "200",
            },
        ],
    }
    assert client.post(f"{API}/payroll/runs", json=body, headers=viewer.headers).status_code == 403
    too_much = {**body, "lines": [{"employee_name": "X", "gross": "10", "deductions": "20"}]}
    assert client.post(f"{API}/payroll/runs", json=too_much, headers=headers).status_code == 422
    received = client.post(f"{API}/payroll/runs", json=body, headers=headers)
    assert received.status_code == 201, received.text
    run = received.json()
    assert (run["status"], run["source"], run["gross"], run["net"], run["employees"]) == (
        "draft",
        "ihrms",
        "5000.0000",
        "4100.0000",
        2,
    )
    # The same run sent again is not taken twice.
    again = client.post(f"{API}/payroll/runs", json=body, headers=headers)
    assert (again.status_code, again.json()["id"]) == (200, run["id"])
    path = f"{API}/payroll/runs/{run['id']}"

    accounts = {
        "salary_account_id": codes["6000"],
        "employer_cost_account_id": codes["6000"],
        "liability_account_id": codes["2200"],
        "net_pay_account_id": codes["1010"],
    }
    wrong = {**accounts, "liability_account_id": codes["1010"]}
    assert client.post(f"{path}/post", json=wrong, headers=headers).status_code == 422
    posted = client.post(f"{path}/post", json=accounts, headers=headers)
    assert posted.status_code == 200, posted.text
    data = posted.json()
    assert (data["status"], data["number"]) == ("posted", 1)
    # 5000 gross and 500 on top are the cost; 900 + 500 is owed; 4100 leaves the bank.
    assert _entry_lines(client, ada, data["journal_entry_id"]) == {
        "6000": "5500.00",
        "2200": "-1400.00",
        "1010": "-4100.00",
    }
    assert client.delete(path, headers=headers).status_code == 409
    voided = client.post(f"{path}/void", json={"entry_date": f"{YEAR}-01-31"}, headers=headers)
    assert voided.json()["status"] == "void"
    assert _balances(client, ada).get("6000", "0.0000") == "0.0000"
    assert [
        row["status"] for row in client.get(f"{API}/payroll/runs", headers=viewer.headers).json()
    ] == ["void"]
