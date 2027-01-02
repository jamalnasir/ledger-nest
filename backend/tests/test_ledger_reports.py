"""Profit and loss, balance sheet and year-end closing."""

from datetime import date
from typing import Any

from fastapi.testclient import TestClient

from app.core.db import utcnow
from tests.helpers import Account, register
from tests.test_ledger import ACCOUNTS, ENTRIES, YEARS, _codes, _member, _period_id, _post

YEAR = utcnow().year
PNL = "/api/v1/ledger/profit-and-loss"
SHEET = "/api/v1/ledger/balance-sheet"
WHOLE_YEAR = {"date_from": f"{YEAR}-01-01", "date_to": f"{YEAR}-12-31"}
YEAR_END = {"as_of": f"{YEAR}-12-31"}


def _trade(client: TestClient, account: Account) -> None:
    """Capital 1000, sales 500 (300 of it still owed), rent 120, a 200 loan."""
    for amount, debit, credit, month in (
        ("1000", "1010", "3000", 1),
        ("200", "1010", "4000", 2),
        ("300", "1100", "4000", 3),
        ("120", "6100", "1010", 3),
        ("200", "1010", "2300", 4),
    ):
        _post(client, account, amount=amount, debit=debit, credit=credit, on=date(YEAR, month, 5))


def _lines(section: list[dict[str, Any]]) -> list[tuple[str, str]]:
    return [(line["code"], line["amount"]) for line in section]


def _year_id(client: TestClient, account: Account, index: int = 0) -> int:
    return int(client.get(YEARS, headers=account.headers).json()[index]["id"])


def _close(client: TestClient, account: Account, year_id: int, code: str = "3100") -> Any:
    return client.post(
        f"{YEARS}/{year_id}/close",
        json={"retained_earnings_account_id": _codes(client, account)[code]},
        headers=account.headers,
    )


def test_profit_and_loss(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    _trade(client, ada)
    # Drafts do not count.
    client.post(
        ENTRIES,
        json={
            "entry_date": f"{YEAR}-02-01",
            "description": "Draft",
            "lines": [
                {"account_id": _codes(client, ada)["6200"], "debit": "999"},
                {"account_id": _codes(client, ada)["1010"], "credit": "999"},
            ],
        },
        headers=ada.headers,
    )

    report = client.get(PNL, params=WHOLE_YEAR, headers=ada.headers).json()
    assert _lines(report["income"]) == [("4000", "500.0000")]
    assert _lines(report["expenses"]) == [("6100", "120.0000")]
    assert (report["total_income"], report["total_expenses"], report["net_profit"]) == (
        "500.0000",
        "120.0000",
        "380.0000",
    )

    # Only entries dated inside the range count.
    february = client.get(
        PNL, params={"date_from": f"{YEAR}-02-01", "date_to": f"{YEAR}-02-28"}, headers=ada.headers
    ).json()
    assert (february["total_income"], february["net_profit"]) == ("200.0000", "200.0000")
    assert february["expenses"] == []

    backwards = client.get(
        PNL, params={"date_from": f"{YEAR}-03-01", "date_to": f"{YEAR}-02-01"}, headers=ada.headers
    )
    assert backwards.status_code == 422


def test_a_loss_is_a_negative_profit(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    _post(client, ada, amount="75", debit="6100", credit="1010", on=date(YEAR, 1, 5))
    report = client.get(PNL, params=WHOLE_YEAR, headers=ada.headers).json()
    assert report["net_profit"] == "-75.0000"
    sheet = client.get(SHEET, params=YEAR_END, headers=ada.headers).json()
    assert (sheet["unclosed_earnings"], sheet["total_assets"]) == ("-75.0000", "-75.0000")


def test_balance_sheet_balances(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    _trade(client, ada)

    sheet = client.get(SHEET, params=YEAR_END, headers=ada.headers).json()
    assert _lines(sheet["assets"]) == [("1010", "1280.0000"), ("1100", "300.0000")]
    assert _lines(sheet["liabilities"]) == [("2300", "200.0000")]
    assert _lines(sheet["equity"]) == [("3000", "1000.0000")]
    assert sheet["unclosed_earnings"] == "380.0000"
    assert (sheet["total_assets"], sheet["total_liabilities"], sheet["total_equity"]) == (
        "1580.0000",
        "200.0000",
        "1380.0000",
    )

    # As of an earlier date, later entries are not there yet.
    january = client.get(SHEET, params={"as_of": f"{YEAR}-01-31"}, headers=ada.headers).json()
    assert (january["total_assets"], january["total_equity"]) == ("1000.0000", "1000.0000")
    assert january["liabilities"] == []


def test_closing_a_year_moves_profit_to_retained_earnings(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    _trade(client, ada)
    year_id = _year_id(client, ada)

    closed = _close(client, ada, year_id)
    assert closed.status_code == 200, closed.text
    year = closed.json()[0]
    assert year["closed"] is True
    assert {p["status"] for p in year["periods"]} == {"closed"}

    entry = client.get(f"{ENTRIES}/{year['closing_entry_id']}", headers=ada.headers).json()
    assert (entry["number"], entry["entry_date"], entry["is_closing"]) == (6, f"{YEAR}-12-31", True)
    assert entry["description"] == f"Year-end closing of FY {YEAR}"
    # Each income and expense account is brought to zero; the difference is the profit.
    assert [(li["account_code"], li["debit"], li["credit"]) for li in entry["lines"]] == [
        ("4000", "500.0000", "0.0000"),
        ("6100", "0.0000", "120.0000"),
        ("3100", "0.0000", "380.0000"),
    ]

    # The balance sheet still balances; the profit is now in retained earnings.
    sheet = client.get(SHEET, params=YEAR_END, headers=ada.headers).json()
    assert _lines(sheet["equity"]) == [("3000", "1000.0000"), ("3100", "380.0000")]
    assert (sheet["unclosed_earnings"], sheet["total_assets"], sheet["total_equity"]) == (
        "0.0000",
        "1580.0000",
        "1380.0000",
    )
    # The profit and loss report for the closed year is unchanged.
    report = client.get(PNL, params=WHOLE_YEAR, headers=ada.headers).json()
    assert report["net_profit"] == "380.0000"
    # Income and expense accounts are at zero after closing.
    balance = client.get(
        "/api/v1/ledger/trial-balance", params=YEAR_END, headers=ada.headers
    ).json()
    assert {r["code"]: (r["debit"], r["credit"]) for r in balance["rows"]}["4000"] == (
        "0.0000",
        "0.0000",
    )


def test_a_closed_year_takes_no_more_entries(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    _trade(client, ada)
    year_id = _year_id(client, ada)
    closing_id = _close(client, ada, year_id).json()[0]["closing_entry_id"]

    assert _close(client, ada, year_id).status_code == 409
    codes = _codes(client, ada)
    late = {
        "entry_date": f"{YEAR}-06-01",
        "description": "Late",
        "post": True,
        "lines": [
            {"account_id": codes["1010"], "debit": "1"},
            {"account_id": codes["4000"], "credit": "1"},
        ],
    }
    assert client.post(ENTRIES, json=late, headers=ada.headers).status_code == 409
    # Its periods cannot be reopened one by one, and its closing entry cannot be reversed.
    period = f"/api/v1/ledger/periods/{_period_id(client, ada, 6)}/reopen"
    refused = client.post(period, headers=ada.headers)
    assert refused.status_code == 409
    assert "Reopen the financial year" in refused.json()["detail"]
    reverse = client.post(
        f"{ENTRIES}/{closing_id}/reverse",
        json={"entry_date": f"{YEAR}-12-31"},
        headers=ada.headers,
    )
    assert reverse.status_code == 409


def test_reopening_a_year_undoes_the_closing(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    _trade(client, ada)
    year_id = _year_id(client, ada)
    first_closing = _close(client, ada, year_id).json()[0]["closing_entry_id"]

    reopened = client.post(f"{YEARS}/{year_id}/reopen", headers=ada.headers)
    assert reopened.status_code == 200, reopened.text
    year = reopened.json()[0]
    assert (year["closed"], year["closing_entry_id"]) == (False, None)
    assert client.post(f"{YEARS}/{year_id}/reopen", headers=ada.headers).status_code == 409

    sheet = client.get(SHEET, params=YEAR_END, headers=ada.headers).json()
    assert _lines(sheet["equity"]) == [("3000", "1000.0000")]
    assert sheet["unclosed_earnings"] == "380.0000"
    original = client.get(f"{ENTRIES}/{first_closing}", headers=ada.headers).json()
    assert original["reversed_by_id"] is not None

    # More entries can go in once a period is reopened, and the year closes again with them.
    client.post(f"/api/v1/ledger/periods/{_period_id(client, ada, 6)}/reopen", headers=ada.headers)
    _post(client, ada, amount="20", debit="6200", credit="1010", on=date(YEAR, 6, 1))
    again = _close(client, ada, year_id).json()[0]
    assert again["closed"] is True
    assert again["closing_entry_id"] not in (None, first_closing)

    sheet = client.get(SHEET, params=YEAR_END, headers=ada.headers).json()
    assert _lines(sheet["equity"]) == [("3000", "1000.0000"), ("3100", "360.0000")]
    assert sheet["unclosed_earnings"] == "0.0000"
    report = client.get(PNL, params=WHOLE_YEAR, headers=ada.headers).json()
    assert report["net_profit"] == "360.0000"


def test_years_close_in_order_and_reopen_in_reverse(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    client.post(YEARS, json={"start_date": f"{YEAR + 1}-01-01"}, headers=ada.headers)
    _post(client, ada, amount="100", debit="1010", credit="4000", on=date(YEAR, 5, 1))
    _post(client, ada, amount="40", debit="1010", credit="4000", on=date(YEAR + 1, 5, 1))
    next_year, this_year = _year_id(client, ada, 0), _year_id(client, ada, 1)

    early = _close(client, ada, next_year)
    assert (early.status_code, early.json()["detail"]) == (409, f"Close FY {YEAR} first")
    assert _close(client, ada, this_year).status_code == 200
    assert _close(client, ada, next_year).status_code == 200

    blocked = client.post(f"{YEARS}/{this_year}/reopen", headers=ada.headers)
    assert (blocked.status_code, blocked.json()["detail"]) == (409, f"Reopen FY {YEAR + 1} first")

    # Each year's closing entry carries only that year's profit.
    sheet = client.get(SHEET, params={"as_of": f"{YEAR + 1}-12-31"}, headers=ada.headers).json()
    assert _lines(sheet["equity"]) == [("3100", "140.0000")]
    second = client.get(
        PNL,
        params={"date_from": f"{YEAR + 1}-01-01", "date_to": f"{YEAR + 1}-12-31"},
        headers=ada.headers,
    ).json()
    assert second["net_profit"] == "40.0000"


def test_a_year_with_no_income_or_expenses_closes_without_an_entry(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    _post(client, ada, amount="1000", debit="1010", credit="3000", on=date(YEAR, 1, 5))
    year = _close(client, ada, _year_id(client, ada)).json()[0]
    assert (year["closed"], year["closing_entry_id"]) == (True, None)
    assert client.get(ENTRIES, headers=ada.headers).json()["total"] == 1
    reopened = client.post(f"{YEARS}/{year['id']}/reopen", headers=ada.headers).json()[0]
    assert reopened["closed"] is False


def test_closing_rules(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    _trade(client, ada)
    year_id = _year_id(client, ada)

    # Retained earnings must be an equity account.
    assert _close(client, ada, year_id, "1010").status_code == 422
    missing = client.post(
        f"{YEARS}/{year_id}/close",
        json={"retained_earnings_account_id": 999_999},
        headers=ada.headers,
    )
    assert missing.status_code == 422
    assert client.post(f"{YEARS}/999999/reopen", headers=ada.headers).status_code == 404

    # A locked last period makes the closing impossible.
    december = f"/api/v1/ledger/periods/{_period_id(client, ada, 12)}"
    client.post(f"{december}/lock", headers=ada.headers)
    locked = _close(client, ada, year_id)
    assert locked.status_code == 409
    assert "locked" in locked.json()["detail"]


def test_closing_with_an_inactive_account_and_a_locked_year_stays_closed(
    client: TestClient,
) -> None:
    ada = register(client, "ada@example.com")
    _trade(client, ada)
    # An inactive account that still holds a balance is closed out like any other.
    codes = _codes(client, ada)
    client.patch(
        f"{ACCOUNTS}/{codes['6100']}",
        json={"code": "6100", "name": "Rent", "is_active": False},
        headers=ada.headers,
    )
    year_id = _year_id(client, ada)
    assert _close(client, ada, year_id).status_code == 200
    sheet = client.get(SHEET, params=YEAR_END, headers=ada.headers).json()
    assert sheet["unclosed_earnings"] == "0.0000"

    # Locking the last period makes the closing permanent.
    client.post(f"/api/v1/ledger/periods/{_period_id(client, ada, 12)}/lock", headers=ada.headers)
    assert client.post(f"{YEARS}/{year_id}/reopen", headers=ada.headers).status_code == 409


def test_roles_and_isolation(client: TestClient) -> None:
    owner = register(client, "owner@example.com")
    _trade(client, owner)
    year_id = _year_id(client, owner)
    viewer = _member(client, owner, "viewer@example.com", "viewer")
    accountant = _member(client, owner, "accountant@example.com", "accountant")
    other = register(client, "other@example.com", "Other Co")

    for path in (PNL, SHEET):
        assert client.get(path, headers=viewer.headers).status_code == 200
        assert (
            client.get(path, params=WHOLE_YEAR | YEAR_END, headers=other.headers).json()[
                "income" if path == PNL else "assets"
            ]
            == []
        )
    assert _close(client, accountant, year_id).status_code == 403
    # Another organisation cannot close this year, nor use this organisation's account.
    assert _close(client, other, year_id).status_code == 404
    stolen = client.post(
        f"{YEARS}/{_year_id(client, other)}/close",
        json={"retained_earnings_account_id": _codes(client, owner)["3100"]},
        headers=other.headers,
    )
    assert stolen.status_code == 422
    assert _close(client, owner, year_id).status_code == 200
    assert client.post(f"{YEARS}/{year_id}/reopen", headers=accountant.headers).status_code == 403
