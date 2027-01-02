"""General ledger: chart of accounts, periods, journal entries and reports."""

from datetime import date
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete, select, update
from sqlalchemy.orm import Session

from app.core.db import utcnow
from app.ledger.models import (
    EntryStatus,
    JournalEntry,
    JournalLine,
    PostedEntryImmutableError,
)
from app.tenancy.context import tenant_context
from tests.helpers import Account, register

ACCOUNTS = "/api/v1/ledger/accounts"
ENTRIES = "/api/v1/ledger/journal-entries"
YEARS = "/api/v1/ledger/fiscal-years"
TODAY = utcnow().date()
YEAR = TODAY.year


def _codes(client: TestClient, account: Account) -> dict[str, int]:
    return {a["code"]: a["id"] for a in client.get(ACCOUNTS, headers=account.headers).json()}


def _body(
    codes: dict[str, int],
    amount: str = "100.00",
    *,
    debit: str = "1010",
    credit: str = "4000",
    on: date = TODAY,
    **extra: Any,
) -> dict[str, Any]:
    return {
        "entry_date": str(on),
        "description": "Cash sale",
        "lines": [
            {"account_id": codes[debit], "debit": amount},
            {"account_id": codes[credit], "credit": amount},
        ],
        **extra,
    }


def _post(client: TestClient, account: Account, **kwargs: Any) -> dict[str, Any]:
    response = client.post(
        ENTRIES, json=_body(_codes(client, account), post=True, **kwargs), headers=account.headers
    )
    assert response.status_code == 201, response.text
    return response.json()  # type: ignore[no-any-return]


def _member(client: TestClient, owner: Account, email: str, role: str) -> Account:
    """A second user with `role` in the owner's organisation."""
    other = register(client, email, f"{role} own co")
    added = client.post(
        "/api/v1/organisations/current/members",
        json={"email": email, "role": role},
        headers=owner.headers,
    )
    assert added.status_code == 201, added.text
    return Account(other.email, other.token, owner.organisation_id)


def _period_id(client: TestClient, account: Account, month: int) -> int:
    years = client.get(YEARS, headers=account.headers).json()
    return int(years[0]["periods"][month - 1]["id"])


# --- Setup and chart of accounts -----------------------------------------------------


def test_a_new_organisation_gets_a_chart_and_a_financial_year(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    accounts = client.get(ACCOUNTS, headers=ada.headers).json()
    assert len(accounts) > 20
    assert {a["type"] for a in accounts} == {"asset", "liability", "equity", "income", "expense"}

    years = client.get(YEARS, headers=ada.headers).json()
    assert [(y["start_date"], y["end_date"]) for y in years] == [(f"{YEAR}-01-01", f"{YEAR}-12-31")]
    periods = years[0]["periods"]
    assert len(periods) == 12
    assert periods[1]["name"] == f"Feb {YEAR}"
    assert {p["status"] for p in periods} == {"open"}


def test_account_create_update_delete(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    created = client.post(
        ACCOUNTS, json={"code": "1020", "name": "Savings", "type": "asset"}, headers=ada.headers
    )
    assert created.status_code == 201
    account_id = created.json()["id"]

    duplicate = client.post(
        ACCOUNTS, json={"code": "1020", "name": "Again", "type": "asset"}, headers=ada.headers
    )
    assert duplicate.status_code == 409

    updated = client.patch(
        f"{ACCOUNTS}/{account_id}",
        json={"code": "1021", "name": "Savings account", "is_active": False},
        headers=ada.headers,
    )
    assert updated.status_code == 200
    assert updated.json() == {
        "id": account_id,
        "code": "1021",
        "name": "Savings account",
        "type": "asset",
        "parent_id": None,
        "is_active": False,
        "cash_flow": None,
        "is_intercompany": False,
    }
    assert client.delete(f"{ACCOUNTS}/{account_id}", headers=ada.headers).status_code == 204
    assert "1021" not in _codes(client, ada)


def test_parent_account_rules(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)

    def create(code: str, type_: str, parent: str) -> int:
        return client.post(
            ACCOUNTS,
            json={"code": code, "name": code, "type": type_, "parent_id": codes[parent]},
            headers=ada.headers,
        ).status_code

    assert create("1011", "asset", "1010") == 201
    # A parent must be of the same type.
    assert create("4001", "income", "1010") == 422
    # An account cannot be moved under its own child.
    child_id = _codes(client, ada)["1011"]
    loop = client.patch(
        f"{ACCOUNTS}/{codes['1010']}",
        json={"code": "1010", "name": "Bank account", "parent_id": child_id},
        headers=ada.headers,
    )
    assert loop.status_code == 422
    # A parent with accounts under it cannot be deleted or posted to.
    assert client.delete(f"{ACCOUNTS}/{codes['1010']}", headers=ada.headers).status_code == 409
    blocked = client.post(ENTRIES, json=_body(codes, post=True), headers=ada.headers)
    assert blocked.status_code == 409
    assert "accounts under it" in blocked.json()["detail"]
    # An account that has entries cannot become a parent.
    _post(client, ada, debit="1000")
    assert create("1001", "asset", "1000") == 409


def test_used_and_inactive_accounts(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)
    _post(client, ada)
    used = client.delete(f"{ACCOUNTS}/{codes['1010']}", headers=ada.headers)
    assert used.status_code == 409

    deactivated = client.patch(
        f"{ACCOUNTS}/{codes['1010']}",
        json={"code": "1010", "name": "Bank account", "is_active": False},
        headers=ada.headers,
    )
    assert deactivated.status_code == 200
    refused = client.post(ENTRIES, json=_body(codes, post=True), headers=ada.headers)
    assert refused.status_code == 409
    assert "inactive" in refused.json()["detail"]


def test_default_chart_can_only_be_added_to_an_empty_organisation(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    assert client.post(f"{ACCOUNTS}/defaults", headers=ada.headers).status_code == 409


# --- Journal entries -----------------------------------------------------------------


def test_draft_can_be_edited_posted_and_then_not_changed(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)

    draft = client.post(ENTRIES, json=_body(codes), headers=ada.headers).json()
    assert (draft["status"], draft["number"], draft["total"]) == ("draft", None, "100.0000")

    edited = client.put(
        f"{ENTRIES}/{draft['id']}",
        json=_body(codes, "250.50", credit="4100", reference="INV-1"),
        headers=ada.headers,
    )
    assert edited.status_code == 200, edited.text
    assert edited.json()["total"] == "250.5000"
    assert [line["account_code"] for line in edited.json()["lines"]] == ["1010", "4100"]

    posted = client.post(f"{ENTRIES}/{draft['id']}/post", headers=ada.headers)
    assert posted.status_code == 200, posted.text
    assert (posted.json()["status"], posted.json()["number"]) == ("posted", 1)
    assert posted.json()["posted_at"] is not None

    url = f"{ENTRIES}/{draft['id']}"
    assert client.put(url, json=_body(codes), headers=ada.headers).status_code == 409
    assert client.delete(url, headers=ada.headers).status_code == 409
    assert client.post(f"{url}/post", headers=ada.headers).status_code == 409
    assert client.get(url, headers=ada.headers).json()["total"] == "250.5000"


def test_a_draft_can_be_deleted(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    draft = client.post(ENTRIES, json=_body(_codes(client, ada)), headers=ada.headers).json()
    assert client.delete(f"{ENTRIES}/{draft['id']}", headers=ada.headers).status_code == 204
    assert client.get(f"{ENTRIES}/{draft['id']}", headers=ada.headers).status_code == 404
    assert client.get(ENTRIES, headers=ada.headers).json() == {"items": [], "total": 0}


def test_an_unbalanced_entry_cannot_be_posted(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)
    body = _body(codes, post=True)
    body["lines"][1]["credit"] = "99.99"
    refused = client.post(ENTRIES, json=body, headers=ada.headers)
    assert refused.status_code == 422
    assert "does not balance" in refused.json()["detail"]
    # Nothing was saved, and no number was used up.
    assert client.get(ENTRIES, headers=ada.headers).json()["total"] == 0
    assert _post(client, ada)["number"] == 1

    # It can be saved as a draft, but still not posted.
    body["post"] = False
    draft = client.post(ENTRIES, json=body, headers=ada.headers)
    assert draft.status_code == 201
    posted = client.post(f"{ENTRIES}/{draft.json()['id']}/post", headers=ada.headers)
    assert posted.status_code == 422


@pytest.mark.parametrize(
    "line",
    [
        {"debit": "10", "credit": "10"},
        {"debit": "0", "credit": "0"},
        {"debit": "-5"},
        {"debit": "1.00001"},
    ],
)
def test_bad_lines_are_refused(client: TestClient, line: dict[str, str]) -> None:
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)
    body = _body(codes)
    body["lines"][0] = {"account_id": codes["1010"], **line}
    assert client.post(ENTRIES, json=body, headers=ada.headers).status_code == 422


def test_a_single_line_entry_cannot_be_posted(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    body = _body(_codes(client, ada), post=True)
    body["lines"].pop()
    assert client.post(ENTRIES, json=body, headers=ada.headers).status_code == 422


def test_numbers_have_no_gaps(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)
    assert _post(client, ada)["number"] == 1
    # A draft takes no number, and neither does a posting that fails.
    client.post(ENTRIES, json=_body(codes), headers=ada.headers)
    failed = client.post(
        ENTRIES, json=_body(codes, post=True, on=date(YEAR + 5, 1, 1)), headers=ada.headers
    )
    assert failed.status_code == 409
    assert _post(client, ada)["number"] == 2
    # Each organisation has its own numbering.
    bob = register(client, "bob@example.com", "Bob Co")
    assert _post(client, bob)["number"] == 1


def test_reversal_cancels_the_entry_and_leaves_it_in_place(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    entry = _post(client, ada, amount="75.25")

    reversed_ = client.post(
        f"{ENTRIES}/{entry['id']}/reverse", json={"entry_date": str(TODAY)}, headers=ada.headers
    )
    assert reversed_.status_code == 201, reversed_.text
    reversal = reversed_.json()
    assert (reversal["number"], reversal["status"]) == (2, "posted")
    assert reversal["reverses_id"] == entry["id"]
    assert reversal["description"] == "Reversal of entry 1: Cash sale"
    assert [(li["account_code"], li["debit"], li["credit"]) for li in reversal["lines"]] == [
        ("1010", "0.0000", "75.2500"),
        ("4000", "75.2500", "0.0000"),
    ]

    original = client.get(f"{ENTRIES}/{entry['id']}", headers=ada.headers).json()
    assert original["reversed_by_id"] == reversal["id"]
    assert original["lines"] == entry["lines"]

    # Once only, and a reversal cannot itself be reversed.
    body = {"entry_date": str(TODAY)}
    for entry_id in (entry["id"], reversal["id"]):
        again = client.post(f"{ENTRIES}/{entry_id}/reverse", json=body, headers=ada.headers)
        assert again.status_code == 409

    balance = client.get("/api/v1/ledger/trial-balance", headers=ada.headers).json()
    assert (balance["total_debit"], balance["total_credit"]) == ("0.0000", "0.0000")


def test_a_draft_cannot_be_reversed(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    draft = client.post(ENTRIES, json=_body(_codes(client, ada)), headers=ada.headers).json()
    refused = client.post(
        f"{ENTRIES}/{draft['id']}/reverse", json={"entry_date": str(TODAY)}, headers=ada.headers
    )
    assert refused.status_code == 409


def test_idempotency_key_makes_a_retry_safe(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    body = _body(_codes(client, ada), post=True)
    headers = {**ada.headers, "Idempotency-Key": "sale-0001"}

    first = client.post(ENTRIES, json=body, headers=headers)
    second = client.post(ENTRIES, json=body, headers=headers)
    assert (first.status_code, second.status_code) == (201, 200)
    assert second.json() == first.json()
    assert client.get(ENTRIES, headers=ada.headers).json()["total"] == 1

    # The same key with different content is a mistake, not a retry.
    different = client.post(ENTRIES, json={**body, "description": "Other"}, headers=headers)
    assert different.status_code == 422
    # Another organisation may use the same key.
    bob = register(client, "bob@example.com", "Bob Co")
    theirs = client.post(
        ENTRIES,
        json=_body(_codes(client, bob), post=True),
        headers={**bob.headers, "Idempotency-Key": "sale-0001"},
    )
    assert theirs.status_code == 201


def test_list_is_newest_first_and_filters_by_status(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)
    _post(client, ada, amount="10")
    _post(client, ada, amount="20")
    client.post(ENTRIES, json=_body(codes, "30"), headers=ada.headers)

    everything = client.get(ENTRIES, headers=ada.headers).json()
    assert everything["total"] == 3
    assert [e["total"] for e in everything["items"]] == ["30.0000", "20.0000", "10.0000"]

    posted = client.get(ENTRIES, params={"status": "posted"}, headers=ada.headers).json()
    assert [e["number"] for e in posted["items"]] == [2, 1]
    page = client.get(ENTRIES, params={"limit": 1, "offset": 1}, headers=ada.headers).json()
    assert (page["total"], [e["total"] for e in page["items"]]) == (3, ["20.0000"])


# --- Periods -------------------------------------------------------------------------


def test_nothing_posts_into_a_closed_or_locked_period(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)
    march = date(YEAR, 3, 15)
    period = f"/api/v1/ledger/periods/{_period_id(client, ada, 3)}"

    closed = client.post(f"{period}/close", headers=ada.headers)
    assert (closed.status_code, closed.json()["status"]) == (200, "closed")
    refused = client.post(ENTRIES, json=_body(codes, post=True, on=march), headers=ada.headers)
    assert refused.status_code == 409
    assert f"Mar {YEAR} is closed" in refused.json()["detail"]
    # A draft can still be saved for that date.
    assert client.post(ENTRIES, json=_body(codes, on=march), headers=ada.headers).status_code == 201

    assert client.post(f"{period}/close", headers=ada.headers).status_code == 409
    assert client.post(f"{period}/reopen", headers=ada.headers).json()["status"] == "open"
    assert _post(client, ada, on=march)["number"] == 1

    assert client.post(f"{period}/lock", headers=ada.headers).json()["status"] == "locked"
    for action in ("reopen", "close", "lock"):
        assert client.post(f"{period}/{action}", headers=ada.headers).status_code == 409
    assert (
        client.post(ENTRIES, json=_body(codes, post=True, on=march), headers=ada.headers)
    ).status_code == 409


def test_a_reversal_needs_an_open_period_too(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    entry = _post(client, ada, on=date(YEAR, 2, 10))
    client.post(f"/api/v1/ledger/periods/{_period_id(client, ada, 2)}/close", headers=ada.headers)

    url = f"{ENTRIES}/{entry['id']}/reverse"
    same_month = client.post(url, json={"entry_date": f"{YEAR}-02-20"}, headers=ada.headers)
    assert same_month.status_code == 409
    next_month = client.post(url, json={"entry_date": f"{YEAR}-03-01"}, headers=ada.headers)
    assert next_month.status_code == 201


def test_financial_years_follow_one_another(client: TestClient) -> None:
    ada = register(client, "ada@example.com")

    def add(start: str) -> int:
        return client.post(YEARS, json={"start_date": start}, headers=ada.headers).status_code

    assert add(f"{YEAR + 1}-01-15") == 422  # not the first of a month
    assert add(f"{YEAR + 2}-01-01") == 409  # leaves a gap
    assert add(f"{YEAR}-07-01") == 409  # overlaps
    assert add(f"{YEAR + 1}-01-01") == 201
    assert add(f"{YEAR - 1}-01-01") == 201

    years = client.get(YEARS, headers=ada.headers).json()
    assert [y["name"] for y in years] == [f"FY {YEAR + 1}", f"FY {YEAR}", f"FY {YEAR - 1}"]
    assert _post(client, ada, on=date(YEAR + 1, 6, 30))["number"] == 1


def test_no_posting_outside_the_financial_years(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    refused = client.post(
        ENTRIES,
        json=_body(_codes(client, ada), post=True, on=date(YEAR - 1, 12, 31)),
        headers=ada.headers,
    )
    assert refused.status_code == 409
    assert "No financial period" in refused.json()["detail"]


# --- Reports -------------------------------------------------------------------------


def test_trial_balance_and_account_transactions(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)
    _post(client, ada, amount="1000", debit="1010", credit="3000", on=date(YEAR, 1, 1))
    _post(client, ada, amount="300", debit="6100", credit="1010", on=date(YEAR, 1, 1))
    # Drafts do not count.
    client.post(ENTRIES, json=_body(codes, "999"), headers=ada.headers)

    balance = client.get(
        "/api/v1/ledger/trial-balance", params={"as_of": f"{YEAR}-01-01"}, headers=ada.headers
    ).json()
    assert [(r["code"], r["debit"], r["credit"]) for r in balance["rows"]] == [
        ("1010", "700.0000", "0.0000"),
        ("3000", "0.0000", "1000.0000"),
        ("6100", "300.0000", "0.0000"),
    ]
    assert (balance["total_debit"], balance["total_credit"]) == ("1000.0000", "1000.0000")

    before = client.get(
        "/api/v1/ledger/trial-balance", params={"as_of": f"{YEAR - 1}-12-31"}, headers=ada.headers
    ).json()
    assert before["rows"] == []

    bank = client.get(f"{ACCOUNTS}/{codes['1010']}/transactions", headers=ada.headers).json()
    assert [(t["number"], t["debit"], t["credit"], t["balance"]) for t in bank["transactions"]] == [
        (1, "1000.0000", "0.0000", "1000.0000"),
        (2, "0.0000", "300.0000", "700.0000"),
    ]
    assert (bank["opening_balance"], bank["closing_balance"]) == ("0.0000", "700.0000")

    # A credit-normal account shows its balance as positive, and earlier entries
    # become the opening balance.
    equity = client.get(
        f"{ACCOUNTS}/{codes['3000']}/transactions",
        params={"date_from": f"{YEAR}-01-02"},
        headers=ada.headers,
    ).json()
    assert equity["transactions"] == []
    assert equity["opening_balance"] == equity["closing_balance"] == "1000.0000"


# --- Roles and isolation -------------------------------------------------------------


def test_roles(client: TestClient) -> None:
    owner = register(client, "owner@example.com")
    codes = _codes(client, owner)
    viewer = _member(client, owner, "viewer@example.com", "viewer")
    clerk = _member(client, owner, "clerk@example.com", "clerk")
    accountant = _member(client, owner, "accountant@example.com", "accountant")
    new_account = {"code": "1999", "name": "Test", "type": "asset"}
    period = f"/api/v1/ledger/periods/{_period_id(client, owner, 6)}/close"

    # A viewer reads everything and changes nothing.
    for path in (ACCOUNTS, ENTRIES, YEARS, "/api/v1/ledger/trial-balance"):
        assert client.get(path, headers=viewer.headers).status_code == 200, path
    assert client.post(ENTRIES, json=_body(codes), headers=viewer.headers).status_code == 403

    # A clerk prepares drafts but cannot post them or change the chart.
    draft = client.post(ENTRIES, json=_body(codes), headers=clerk.headers)
    assert draft.status_code == 201
    entry = f"{ENTRIES}/{draft.json()['id']}"
    assert (
        client.post(ENTRIES, json=_body(codes, post=True), headers=clerk.headers).status_code == 403
    )
    assert client.post(f"{entry}/post", headers=clerk.headers).status_code == 403
    assert client.post(ACCOUNTS, json=new_account, headers=clerk.headers).status_code == 403

    # An accountant posts, reverses and maintains the chart, but does not manage periods.
    assert client.post(f"{entry}/post", headers=accountant.headers).status_code == 200
    reverse = client.post(
        f"{entry}/reverse", json={"entry_date": str(TODAY)}, headers=accountant.headers
    )
    assert reverse.status_code == 201
    assert client.post(ACCOUNTS, json=new_account, headers=accountant.headers).status_code == 201
    assert client.post(period, headers=accountant.headers).status_code == 403
    next_year = {"start_date": f"{YEAR + 1}-01-01"}
    assert client.post(YEARS, json=next_year, headers=accountant.headers).status_code == 403
    assert client.post(period, headers=owner.headers).status_code == 200


def test_one_organisation_cannot_reach_anothers_ledger(client: TestClient) -> None:
    ada = register(client, "ada@example.com", "Ada Co")
    bob = register(client, "bob@example.com", "Bob Co")
    ada_codes, bob_codes = _codes(client, ada), _codes(client, bob)
    entry = _post(client, ada)

    assert client.get(f"{ENTRIES}/{entry['id']}", headers=bob.headers).status_code == 404
    assert (
        client.post(
            f"{ENTRIES}/{entry['id']}/reverse",
            json={"entry_date": str(TODAY)},
            headers=bob.headers,
        )
    ).status_code == 404
    assert client.get(ENTRIES, headers=bob.headers).json()["total"] == 0
    assert client.get("/api/v1/ledger/trial-balance", headers=bob.headers).json()["rows"] == []

    account = f"{ACCOUNTS}/{ada_codes['1010']}"
    assert client.get(f"{account}/transactions", headers=bob.headers).status_code == 404
    assert client.delete(account, headers=bob.headers).status_code == 404
    period = f"/api/v1/ledger/periods/{_period_id(client, ada, 1)}/close"
    assert client.post(period, headers=bob.headers).status_code == 404

    # Another organisation's account cannot be used in an entry or as a parent.
    stolen = _body(bob_codes)
    stolen["lines"][0]["account_id"] = ada_codes["1010"]
    assert client.post(ENTRIES, json=stolen, headers=bob.headers).status_code == 422
    parent = client.post(
        ACCOUNTS,
        json={"code": "1011", "name": "X", "type": "asset", "parent_id": ada_codes["1010"]},
        headers=bob.headers,
    )
    assert parent.status_code == 422


# --- Immutability below the API ------------------------------------------------------


def test_posted_entries_cannot_be_changed_in_code_either(
    client: TestClient, session: Session
) -> None:
    ada = register(client, "ada@example.com")
    posted = _post(client, ada)
    draft = client.post(ENTRIES, json=_body(_codes(client, ada)), headers=ada.headers).json()

    def attempt(change: Any) -> None:
        with tenant_context(ada.organisation_id), pytest.raises(PostedEntryImmutableError):
            entry = session.scalars(
                select(JournalEntry).where(JournalEntry.id == posted["id"])
            ).one()
            change(entry)
            session.flush()
        session.rollback()

    attempt(lambda e: setattr(e, "description", "Changed"))
    attempt(lambda e: setattr(e, "status", EntryStatus.DRAFT))
    attempt(lambda e: setattr(e.lines[0], "debit", 1))
    attempt(lambda e: e.lines.pop())
    attempt(lambda e: e.lines.append(JournalLine(line_no=9, account_id=1, debit=1)))
    attempt(session.delete)

    with tenant_context(ada.organisation_id):
        for statement in (
            update(JournalEntry).values(description="Changed"),
            delete(JournalLine),
            delete(JournalEntry).where(JournalEntry.status == EntryStatus.DRAFT),
        ):
            with pytest.raises(PostedEntryImmutableError):
                session.execute(statement)

        # A draft is still free to change.
        entry = session.scalars(select(JournalEntry).where(JournalEntry.id == draft["id"])).one()
        entry.description = "Changed"
        entry.lines.pop()
        session.commit()
        assert len(entry.lines) == 1


# --- Entries in another currency -----------------------------------------------------


def test_an_entry_in_a_foreign_currency_is_kept_in_both(client: TestClient) -> None:
    ada = register(client, "ada@example.com")  # the organisation's currency is USD
    codes = _codes(client, ada)
    body = {
        "entry_date": str(TODAY),
        "description": "Sale to a customer in Europe",
        "currency": "EUR",
        "exchange_rate": "1.0837",
        "post": True,
        "lines": [
            {"account_id": codes["1010"], "debit": "100.00"},
            {"account_id": codes["4000"], "credit": "33.33"},
            {"account_id": codes["4000"], "credit": "33.33"},
            {"account_id": codes["4100"], "credit": "33.34"},
        ],
    }
    posted = client.post(ENTRIES, json=body, headers=ada.headers)
    assert posted.status_code == 201, posted.text
    entry = posted.json()
    assert (entry["currency"], entry["exchange_rate"], entry["total"]) == (
        "EUR",
        "1.0837",
        "108.3700",
    )
    # Each line is converted and rounded: 36.12 + 36.12 + 36.13 = 108.37, so nothing is
    # left over here, and the ledger balances in USD.
    assert [
        (row["foreign_debit"], row["foreign_credit"], row["debit"], row["credit"])
        for row in entry["lines"]
    ] == [
        ("100.0000", "0.0000", "108.3700", "0.0000"),
        ("0.0000", "33.3300", "0.0000", "36.1200"),
        ("0.0000", "33.3300", "0.0000", "36.1200"),
        ("0.0000", "33.3400", "0.0000", "36.1300"),
    ]

    # The reversal uses the same rate and both sets of amounts, swapped.
    reversal = client.post(
        f"{ENTRIES}/{entry['id']}/reverse", json={"entry_date": str(TODAY)}, headers=ada.headers
    ).json()
    assert (reversal["currency"], reversal["lines"][0]["foreign_credit"]) == ("EUR", "100.0000")
    balance = client.get(
        "/api/v1/ledger/trial-balance", params={"as_of": str(TODAY)}, headers=ada.headers
    ).json()
    assert (balance["total_debit"], balance["total_credit"]) == ("0.0000", "0.0000")


def test_foreign_currency_rounding_and_rules(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)

    def entry(lines: list[dict[str, Any]], **extra: Any) -> Any:
        body = {"entry_date": str(TODAY), "description": "Foreign", "lines": lines, **extra}
        return client.post(ENTRIES, json=body, headers=ada.headers)

    split = [
        {"account_id": codes["1010"], "debit": "10.00"},
        {"account_id": codes["4000"], "credit": "5.00"},
        {"account_id": codes["4100"], "credit": "5.00"},
    ]
    # 10 at 0.333 is 3.33, but two halves are 1.67 each (3.34). One credit gives up a cent.
    rounded = entry(split, currency="GBP", exchange_rate="0.333", post=True)
    assert rounded.status_code == 201, rounded.text
    assert [(row["debit"], row["credit"]) for row in rounded.json()["lines"]] == [
        ("3.3300", "0.0000"),
        ("0.0000", "1.6600"),
        ("0.0000", "1.6700"),
    ]

    assert entry(split, currency="GBP").status_code == 422  # no rate
    assert entry(split, currency="gbp", exchange_rate="1.2").status_code == 422
    assert entry(split, currency="GBP", exchange_rate="0").status_code == 422
    worthless = entry(split, currency="VND", exchange_rate="0.00004")
    assert worthless.status_code == 422
    # The organisation's own currency needs no rate and is stored as a plain entry.
    own = entry(split, currency="USD", post=True).json()
    assert (own["currency"], own["exchange_rate"], own["lines"][0]["foreign_debit"]) == (
        None,
        None,
        "0.0000",
    )

    # A draft may be out of balance; it cannot be posted until its own currency balances.
    uneven = [
        {"account_id": codes["1010"], "debit": "10.00"},
        {"account_id": codes["4000"], "credit": "9.00"},
    ]
    draft = entry(uneven, currency="EUR", exchange_rate="1.1")
    assert draft.status_code == 201
    refused = client.post(f"{ENTRIES}/{draft.json()['id']}/post", headers=ada.headers)
    assert refused.status_code == 422
    assert "EUR 10.00" in refused.json()["detail"]
    fixed = client.put(
        f"{ENTRIES}/{draft.json()['id']}",
        json={
            "entry_date": str(TODAY),
            "description": "Now in the organisation's currency",
            "lines": [
                {"account_id": codes["1010"], "debit": "10.00"},
                {"account_id": codes["4000"], "credit": "10.00"},
            ],
        },
        headers=ada.headers,
    ).json()
    assert (fixed["currency"], fixed["lines"][0]["debit"]) == (None, "10.0000")
