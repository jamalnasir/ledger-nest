"""Banking: bank accounts, statement import, matching and reconciliation."""

from typing import Any

from fastapi.testclient import TestClient

from app.core.db import utcnow
from tests.helpers import Account, register
from tests.test_ledger import ENTRIES, _codes, _member, _post

YEAR = utcnow().year
BANK = "/api/v1/banking/accounts"
LINES = "/api/v1/banking/statement-lines"

CSV = f"""Date,Description,Amount,Reference
{YEAR}-01-05,Opening deposit,1000.00,DEP1
{YEAR}-01-10,Card payment - stationery,-45.50,
{YEAR}-01-10,Card payment - stationery,-45.50,
{YEAR}-01-20,Bank charges,-12.00,FEE
"""


def _bank(client: TestClient, account: Account, code: str = "1010", name: str = "Main") -> Any:
    response = client.post(
        BANK,
        json={"name": name, "account_id": _codes(client, account)[code]},
        headers=account.headers,
    )
    assert response.status_code == 201, response.text
    return response.json()


def _import(
    client: TestClient, account: Account, bank_id: int, text: str = CSV, **extra: Any
) -> Any:
    return client.post(
        f"{BANK}/{bank_id}/import", json={"csv_text": text, **extra}, headers=account.headers
    )


def _lines(client: TestClient, account: Account, bank_id: int, **params: Any) -> list[Any]:
    page = client.get(
        f"{BANK}/{bank_id}/statement-lines", params=params, headers=account.headers
    ).json()
    return page["items"]  # type: ignore[no-any-return]


def _by_description(client: TestClient, account: Account, bank_id: int) -> dict[str, Any]:
    return {line["description"]: line for line in _lines(client, account, bank_id)}


def _report(client: TestClient, account: Account, bank_id: int, as_of: str) -> Any:
    return client.get(
        f"{BANK}/{bank_id}/reconciliation-report", params={"as_of": as_of}, headers=account.headers
    ).json()


def test_bank_accounts(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)
    bank = _bank(client, ada)
    assert (bank["account_code"], bank["ledger_balance"], bank["unmatched_lines"]) == (
        "1010",
        "0.0000",
        0,
    )
    assert bank["reconciled_to"] is None

    # One bank account per ledger account, and only asset accounts.
    again = client.post(
        BANK, json={"name": "Other", "account_id": codes["1010"]}, headers=ada.headers
    )
    assert again.status_code == 409
    not_asset = client.post(
        BANK, json={"name": "Loan", "account_id": codes["2300"]}, headers=ada.headers
    )
    assert not_asset.status_code == 422

    updated = client.put(
        f"{BANK}/{bank['id']}",
        json={"name": "Current account", "account_id": codes["1010"], "bank_name": "First Bank"},
        headers=ada.headers,
    )
    assert (updated.json()["name"], updated.json()["bank_name"]) == (
        "Current account",
        "First Bank",
    )
    _post(client, ada, amount="250", debit="1010", credit="3000")
    assert client.get(BANK, headers=ada.headers).json()[0]["ledger_balance"] == "250.0000"

    assert client.delete(f"{BANK}/{bank['id']}", headers=ada.headers).status_code == 204


def test_import_skips_lines_already_there(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    bank_id = _bank(client, ada)["id"]

    first = _import(client, ada, bank_id)
    assert first.json() == {"imported": 4, "duplicates": 0, "locked": 0}
    # Two lines that are alike in every way are both kept, and both recognised again.
    assert _import(client, ada, bank_id).json() == {"imported": 0, "duplicates": 4, "locked": 0}
    more = CSV + f"{YEAR}-01-25,Interest,3.10,\n"
    assert _import(client, ada, bank_id, more).json()["imported"] == 1

    lines = _lines(client, ada, bank_id)
    assert [(line["line_date"], line["amount"]) for line in lines] == [
        (f"{YEAR}-01-25", "3.1000"),
        (f"{YEAR}-01-20", "-12.0000"),
        (f"{YEAR}-01-10", "-45.5000"),
        (f"{YEAR}-01-10", "-45.5000"),
        (f"{YEAR}-01-05", "1000.0000"),
    ]
    bank = client.get(f"{BANK}/{bank_id}", headers=ada.headers).json()
    assert (bank["statement_balance"], bank["unmatched_lines"]) == ("900.1000", 5)
    # A bank account with statement lines cannot be deleted.
    assert client.delete(f"{BANK}/{bank_id}", headers=ada.headers).status_code == 409


def test_import_reads_common_bank_formats(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    bank_id = _bank(client, ada)["id"]
    text = (
        "Transaction Date,Details,Money In,Money Out\n"
        f'31/01/{YEAR},"Sale, paid by card","1,250.00",\n'
        f"01/02/{YEAR},Rent,,(800.00)\n"
        f"02/02/{YEAR},Balance carried forward,,\n"
    )
    imported = _import(client, ada, bank_id, text, date_format="dmy")
    assert imported.json()["imported"] == 2
    assert [(line["line_date"], line["amount"]) for line in _lines(client, ada, bank_id)] == [
        (f"{YEAR}-02-01", "-800.0000"),
        (f"{YEAR}-01-31", "1250.0000"),
    ]

    wrong_format = _import(client, ada, bank_id, text, date_format="mdy")
    assert wrong_format.status_code == 422
    assert "Row 2" in wrong_format.json()["detail"]
    no_amount = _import(client, ada, bank_id, "Date,Description\n2027-01-01,x\n")
    assert no_amount.status_code == 422
    assert _import(client, ada, bank_id, "Date,Description,Amount\n").status_code == 422


def test_matching_and_creating_entries(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)
    bank_id = _bank(client, ada)["id"]
    deposit = _post(client, ada, amount="1000", debit="1010", credit="3000")
    other = _post(client, ada, amount="999", debit="1010", credit="3000")
    _import(client, ada, bank_id)
    lines = _by_description(client, ada, bank_id)
    opening, charges = lines["Opening deposit"], lines["Bank charges"]

    found = client.get(f"{LINES}/{opening['id']}/candidates", headers=ada.headers).json()
    assert [(c["entry_id"], c["amount"]) for c in found] == [(deposit["id"], "1000.0000")]
    wrong = client.post(
        f"{LINES}/{opening['id']}/match",
        json={"journal_line_id": other["lines"][0]["id"]},
        headers=ada.headers,
    )
    assert wrong.status_code == 422  # the amounts differ
    matched = client.post(
        f"{LINES}/{opening['id']}/match",
        json={"journal_line_id": found[0]["journal_line_id"]},
        headers=ada.headers,
    )
    assert matched.status_code == 200, matched.text
    assert matched.json()["match"]["entry_id"] == deposit["id"]
    # A matched entry is no longer offered, and a matched line cannot be deleted.
    assert client.get(f"{LINES}/{opening['id']}/candidates", headers=ada.headers).json() == []
    assert client.delete(f"{LINES}/{opening['id']}", headers=ada.headers).status_code == 409

    unmatched = client.post(f"{LINES}/{opening['id']}/unmatch", headers=ada.headers)
    assert unmatched.json()["match"] is None

    # Bank charges are not in the books: an entry is posted from the line and matched.
    created = client.post(
        f"{LINES}/{charges['id']}/create-entry",
        json={"account_id": codes["6600"]},
        headers=ada.headers,
    )
    assert created.status_code == 200, created.text
    entry = client.get(
        f"{ENTRIES}/{created.json()['match']['entry_id']}", headers=ada.headers
    ).json()
    assert (entry["entry_date"], entry["description"], entry["reference"]) == (
        f"{YEAR}-01-20",
        "Bank charges",
        "FEE",
    )
    assert [(row["account_code"], row["debit"], row["credit"]) for row in entry["lines"]] == [
        ("1010", "0.0000", "12.0000"),
        ("6600", "12.0000", "0.0000"),
    ]
    same_account = client.post(
        f"{LINES}/{opening['id']}/create-entry",
        json={"account_id": codes["1010"]},
        headers=ada.headers,
    )
    assert same_account.status_code == 422
    assert len(_lines(client, ada, bank_id, unmatched=True)) == 3


def test_reconciliation(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)
    bank_id = _bank(client, ada)["id"]
    january = f"{YEAR}-01-31"
    on = utcnow().date().replace(month=1, day=5)
    _post(client, ada, amount="1000", debit="1010", credit="3000", on=on)
    # A payment that has not reached the bank by the end of January.
    _post(client, ada, amount="300", debit="6100", credit="1010", on=on.replace(day=30))
    _import(client, ada, bank_id)

    before = _report(client, ada, bank_id, january)
    assert (before["statement_balance"], before["ledger_balance"]) == ("897.0000", "700.0000")
    assert (before["unmatched_count"], before["not_in_ledger_total"]) == (4, "897.0000")
    assert before["outstanding_total"] == "700.0000"

    finish = {"statement_date": january, "statement_balance": "897.00"}
    path = f"{BANK}/{bank_id}/reconciliations"
    refused = client.post(path, json=finish, headers=ada.headers)
    assert refused.status_code == 409
    assert "4 statement lines" in refused.json()["detail"]

    for line in _lines(client, ada, bank_id):
        if line["description"] == "Opening deposit":
            found = client.get(f"{LINES}/{line['id']}/candidates", headers=ada.headers).json()
            body = {"journal_line_id": found[0]["journal_line_id"]}
            client.post(f"{LINES}/{line['id']}/match", json=body, headers=ada.headers)
        else:
            account = codes["6600" if line["description"] == "Bank charges" else "6300"]
            made = client.post(
                f"{LINES}/{line['id']}/create-entry",
                json={"account_id": account},
                headers=ada.headers,
            )
            assert made.status_code == 200, made.text

    # Everything on the statement is in the books; the rent payment is still outstanding.
    after = _report(client, ada, bank_id, january)
    assert (after["statement_balance"], after["ledger_balance"]) == ("897.0000", "597.0000")
    assert (after["unmatched_count"], after["not_in_ledger"]) == (0, [])
    assert [(item["description"], item["amount"]) for item in after["outstanding"]] == [
        ("Cash sale", "-300.0000")
    ]

    wrong_balance = client.post(
        path, json={**finish, "statement_balance": "900"}, headers=ada.headers
    )
    assert wrong_balance.status_code == 409
    assert "3.00 are missing" in wrong_balance.json()["detail"]

    finished = client.post(path, json=finish, headers=ada.headers)
    assert finished.status_code == 201, finished.text
    assert (finished.json()["ledger_balance"], finished.json()["outstanding_total"]) == (
        "597.0000",
        "-300.0000",
    )
    assert client.get(f"{BANK}/{bank_id}", headers=ada.headers).json()["reconciled_to"] == january

    # Reconciled lines are locked: no unmatching, deleting or adding to that stretch.
    line = _lines(client, ada, bank_id)[0]
    assert line["locked"] is True
    assert client.post(f"{LINES}/{line['id']}/unmatch", headers=ada.headers).status_code == 409
    assert client.delete(f"{LINES}/{line['id']}", headers=ada.headers).status_code == 409
    late = CSV + f"{YEAR}-01-28,Late line,5.00,\n{YEAR}-02-03,Rent,-300.00,\n"
    assert _import(client, ada, bank_id, late).json() == {
        "imported": 1,
        "duplicates": 4,
        "locked": 1,
    }
    by_hand = client.post(
        f"{BANK}/{bank_id}/statement-lines",
        json={"line_date": january, "description": "By hand", "amount": "1"},
        headers=ada.headers,
    )
    assert by_hand.status_code == 422
    assert client.post(path, json=finish, headers=ada.headers).status_code == 409

    # Only an admin can undo it, which unlocks the lines.
    accountant = _member(client, ada, "amira@example.com", "accountant")
    latest = f"{path}/latest"
    assert client.delete(latest, headers=accountant.headers).status_code == 403
    assert client.delete(latest, headers=ada.headers).status_code == 204
    assert client.post(f"{LINES}/{line['id']}/unmatch", headers=ada.headers).status_code == 200
    assert client.get(path, headers=ada.headers).json() == []


def test_banking_roles_and_isolation(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    bob = register(client, "bob@example.com", "Bob & Co")
    viewer = _member(client, ada, "vera@example.com", "viewer")
    clerk = _member(client, ada, "chen@example.com", "clerk")
    codes = _codes(client, ada)
    bank_id = _bank(client, ada)["id"]

    new_bank = {"name": "Cash", "account_id": codes["1000"]}
    assert client.post(BANK, json=new_bank, headers=clerk.headers).status_code == 403
    assert _import(client, viewer, bank_id).status_code == 403
    assert _import(client, clerk, bank_id).status_code == 200
    line = _lines(client, viewer, bank_id)[0]
    # A clerk matches; creating an entry posts to the ledger, which needs an accountant.
    make = client.post(
        f"{LINES}/{line['id']}/create-entry",
        json={"account_id": codes["6600"]},
        headers=clerk.headers,
    )
    assert make.status_code == 403

    assert client.get(BANK, headers=bob.headers).json() == []
    assert client.get(f"{BANK}/{bank_id}", headers=bob.headers).status_code == 404
    assert _import(client, bob, bank_id).status_code == 404
    assert client.get(f"{LINES}/{line['id']}/candidates", headers=bob.headers).status_code == 404
