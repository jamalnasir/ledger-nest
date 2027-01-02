"""Fixed assets: the register, depreciation runs and disposal."""

from typing import Any

from fastapi.testclient import TestClient

from tests.helpers import Account, register
from tests.test_ledger import YEAR, _codes, _member
from tests.test_tax import _entry_lines

ASSETS = "/api/v1/assets"
RUNS = f"{ASSETS}/depreciation"
VOID = {"entry_date": f"{YEAR}-12-31"}


def _asset(client: TestClient, ada: Account, codes: dict[str, int], code: str, **body: Any) -> Any:
    return client.post(
        ASSETS,
        json={
            "code": code,
            "name": code,
            "acquired_on": f"{YEAR}-01-15",
            "cost": "12000",
            "useful_life_months": 24,
            "asset_account_id": codes["1500"],
            "accumulated_account_id": codes["1510"],
            "expense_account_id": codes["6700"],
            **body,
        },
        headers=ada.headers,
    )


def _run(client: TestClient, ada: Account, month: int) -> Any:
    days = {1: 31, 2: 29 if YEAR % 4 == 0 and (YEAR % 100 != 0 or YEAR % 400 == 0) else 28, 3: 31}
    return client.post(
        RUNS, json={"period_end": f"{YEAR}-{month:02d}-{days[month]}"}, headers=ada.headers
    )


def test_straight_line_depreciation_and_voiding(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    viewer = _member(client, ada, "vera@example.com", "viewer")
    codes = _codes(client, ada)
    van = _asset(client, ada, codes, "VAN")
    assert van.status_code == 201, van.text
    assert van.json()["book_value"] == "12000.0000"
    assert _asset(client, ada, codes, "VAN").status_code == 409
    assert _asset(client, ada, codes, "X", useful_life_months=None).status_code == 422
    assert _asset(client, ada, codes, "X", accumulated_account_id=codes["1500"]).status_code == 422
    assert _asset(client, ada, codes, "X", expense_account_id=codes["4000"]).status_code == 422
    assert _asset(client, viewer, codes, "X").status_code == 403
    # One with something left at the end: 6000 less 600 over 12 months is 450 a month.
    _asset(client, ada, codes, "PC", cost="6000", salvage_value="600", useful_life_months=12)

    assert (
        client.post(RUNS, json={"period_end": f"{YEAR}-01-30"}, headers=ada.headers).status_code
        == 422
    )
    preview = client.get(
        f"{RUNS}/preview", params={"period_end": f"{YEAR}-02-28"}, headers=ada.headers
    )
    # Not a month end in a leap year, and then refused; otherwise two months of each.
    if preview.status_code == 200:
        assert preview.json()["total"] == "1900.0000"

    january = _run(client, ada, 1)
    assert january.status_code == 201, january.text
    assert january.json()["total"] == "950.0000"
    assert _entry_lines(client, ada, january.json()["journal_entry_id"]) == {
        "6700": "950.00",
        "1510": "-950.00",
    }
    assert _run(client, ada, 1).status_code == 409
    # March catches up February as well.
    march = _run(client, ada, 3)
    assert march.json()["total"] == "1900.0000"
    register_out = client.get(ASSETS, headers=viewer.headers).json()
    assert register_out["total_accumulated"] == "2850.0000"
    assert register_out["total_book_value"] == "15150.0000"

    van_path = f"{ASSETS}/{van.json()['id']}"
    detail = client.get(van_path, headers=ada.headers).json()
    assert [row["amount"] for row in detail["history"]] == ["1000.0000", "500.0000"]
    assert detail["is_locked"] is True
    # With depreciation posted, the name can change but the cost cannot.
    body = {
        "code": "VAN",
        "name": "Delivery van",
        "acquired_on": f"{YEAR}-01-15",
        "cost": "12000",
        "useful_life_months": 24,
        "asset_account_id": codes["1500"],
        "accumulated_account_id": codes["1510"],
        "expense_account_id": codes["6700"],
    }
    assert client.put(van_path, json=body, headers=ada.headers).json()["name"] == "Delivery van"
    assert (
        client.put(van_path, json={**body, "cost": "9000"}, headers=ada.headers).status_code == 409
    )
    assert client.delete(van_path, headers=ada.headers).status_code == 409

    # Only the newest run can be voided.
    january_path = f"{RUNS}/{january.json()['id']}/void"
    assert client.post(january_path, json=VOID, headers=ada.headers).status_code == 409
    voided = client.post(f"{RUNS}/{march.json()['id']}/void", json=VOID, headers=ada.headers)
    assert voided.status_code == 200, voided.text
    detail = client.get(van_path, headers=ada.headers).json()
    assert (detail["accumulated_depreciation"], detail["depreciated_through"]) == (
        "500.0000",
        f"{YEAR}-01-31",
    )
    assert [run["status"] for run in client.get(RUNS, headers=ada.headers).json()] == [
        "void",
        "posted",
    ]


def test_declining_balance_and_an_asset_brought_in(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)
    # 24% a year is 2% a month of what is left: 200, then 196.
    _asset(client, ada, codes, "PRESS", cost="10000", method="declining_balance", annual_rate="24")
    assert _asset(client, ada, codes, "X", method="declining_balance").status_code == 422
    # Already written off 9900 of 10000 elsewhere, up to last December: 100 is left.
    assert (
        _asset(
            client, ada, codes, "OLD", cost="10000", opening_accumulated_depreciation="9900"
        ).status_code
        == 422
    )
    old = _asset(
        client,
        ada,
        codes,
        "OLD",
        cost="10000",
        acquired_on=f"{YEAR - 2}-01-01",
        opening_accumulated_depreciation="9900",
        depreciated_through=f"{YEAR - 1}-12-31",
    )
    assert old.status_code == 201, old.text
    january = _run(client, ada, 1).json()
    assert {line["code"]: line["amount"] for line in january["lines"]} == {
        "OLD": "100.0000",
        "PRESS": "200.0000",
    }
    march = _run(client, ada, 3).json()
    # February 196.00 and March 192.08; the old one has nothing left.
    assert {line["code"]: line["amount"] for line in march["lines"]} == {"PRESS": "388.0800"}


def test_disposal_posts_the_gain_or_loss(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)
    van = _asset(client, ada, codes, "VAN").json()
    _run(client, ada, 3)  # three months at 500
    path = f"{ASSETS}/{van['id']}"

    def dispose(**body: Any) -> Any:
        return client.post(
            f"{path}/dispose", json={"disposed_on": f"{YEAR}-04-10", **body}, headers=ada.headers
        )

    # Sold for 11000 with a book value of 10500: a gain of 500.
    assert dispose(proceeds="11000").status_code == 422
    assert dispose(proceeds="11000", proceeds_account_id=codes["1010"]).status_code == 422
    assert dispose(disposed_on=f"{YEAR}-02-10").status_code == 409
    sold = dispose(
        proceeds="11000", proceeds_account_id=codes["1010"], gain_loss_account_id=codes["4100"]
    )
    assert sold.status_code == 200, sold.text
    assert sold.json()["status"] == "disposed"
    assert _entry_lines(client, ada, sold.json()["disposal_entry_id"]) == {
        "1500": "-12000.00",
        "1510": "1500.00",
        "1010": "11000.00",
        "4100": "-500.00",
    }
    assert client.get(ASSETS, headers=ada.headers).json()["total_cost"] == "0.0000"
    assert dispose().status_code == 409
    # A disposed asset is not depreciated, and the run before it cannot be voided.
    assert (
        client.get(
            f"{RUNS}/preview", params={"period_end": f"{YEAR}-04-30"}, headers=ada.headers
        ).json()["lines"]
        == []
    )
    run_id = client.get(RUNS, headers=ada.headers).json()[0]["id"]
    assert client.post(f"{RUNS}/{run_id}/void", json=VOID, headers=ada.headers).status_code == 409

    undone = client.post(f"{path}/undo-disposal", json=VOID, headers=ada.headers)
    assert undone.status_code == 200, undone.text
    assert undone.json()["status"] == "active"
    # Scrapped for nothing: the whole book value is a loss.
    scrapped = dispose(gain_loss_account_id=codes["6900"])
    assert _entry_lines(client, ada, scrapped.json()["disposal_entry_id"]) == {
        "1500": "-12000.00",
        "1510": "1500.00",
        "6900": "10500.00",
    }
