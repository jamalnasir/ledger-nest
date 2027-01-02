"""Approval workflows, automation rules, portals and online payment."""

import hashlib
import hmac
import json
import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from app.core import mail
from app.portal.providers import ProviderError, StripeProvider
from tests.helpers import Account, register
from tests.test_ledger import ENTRIES, TODAY, _codes, _member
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
        "lines": [{"description": "Work", "unit_price": amount, "account_id": codes["4000"]}],
        **extra,
    }
    return client.post(f"{API}/sales/invoices", json=body, headers=who.headers)


def test_a_large_invoice_needs_approval_before_it_is_posted(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    clerk = _member(client, ada, "cleo@example.com", "accountant")
    viewer = _member(client, ada, "vera@example.com", "viewer")
    codes = _codes(client, ada)
    customer = _party(client, ada, "customer")
    rule = {"kind": "invoice", "min_amount": "1000", "approver_role": "admin"}
    assert client.put(f"{API}/approvals/rules", json=rule, headers=clerk.headers).status_code == 403
    assert (
        client.put(
            f"{API}/approvals/rules", json={**rule, "kind": "x"}, headers=ada.headers
        ).status_code
        == 422
    )
    assert (
        client.put(
            f"{API}/approvals/rules", json={**rule, "approver_role": "viewer"}, headers=ada.headers
        ).status_code
        == 422
    )
    saved = client.put(f"{API}/approvals/rules", json=rule, headers=ada.headers)
    assert saved.status_code == 200, saved.text
    assert next(row for row in saved.json() if row["kind"] == "invoice")["is_active"] is True

    # Below the amount nothing changes.
    assert _invoice(client, clerk, customer, codes, "999", post=True).status_code == 201
    # At the amount, posting is refused, whether in one step or from a draft.
    refused = _invoice(client, clerk, customer, codes, "1000", post=True)
    assert refused.status_code == 409
    assert "needs approval" in refused.json()["detail"]
    draft = _invoice(client, clerk, customer, codes, "1000").json()
    post = f"{API}/sales/invoices/{draft['id']}/post"
    assert client.post(post, headers=clerk.headers).status_code == 409
    where = {"kind": "invoice", "document_id": draft["id"]}
    state = client.get(f"{API}/approvals/status", params=where, headers=clerk.headers).json()
    assert (state["required"], state["approved"], state["request"]) == (True, False, None)

    asked = client.post(
        f"{API}/approvals/requests", json={**where, "note": "Big job"}, headers=clerk.headers
    )
    assert asked.status_code == 201, asked.text
    request = asked.json()
    assert (request["status"], request["amount"], request["can_decide"]) == (
        "pending",
        "1000.0000",
        False,
    )
    decide = f"{API}/approvals/requests/{request['id']}"
    # Not the person who asked, and not someone below the approver's role.
    assert client.post(f"{decide}/approve", json={}, headers=clerk.headers).status_code == 403
    assert client.post(f"{decide}/approve", json={}, headers=viewer.headers).status_code == 403
    pending = client.get(f"{API}/approvals/requests", headers=ada.headers).json()
    assert [(row["id"], row["can_decide"]) for row in pending] == [(request["id"], True)]
    approved = client.post(f"{decide}/approve", json={"note": "Fine"}, headers=ada.headers)
    assert approved.json()["status"] == "approved"
    assert client.post(f"{decide}/reject", json={}, headers=ada.headers).status_code == 409

    # A draft changed after approval needs approving again.
    changed = client.put(
        f"{API}/sales/invoices/{draft['id']}",
        json={
            "customer_id": customer,
            "invoice_date": str(TODAY),
            "lines": [{"description": "Work", "unit_price": "1200", "account_id": codes["4000"]}],
        },
        headers=clerk.headers,
    )
    assert changed.status_code == 200, changed.text
    again = client.post(post, headers=clerk.headers)
    assert again.status_code == 409 and "changed since it was approved" in again.json()["detail"]
    second = client.post(f"{API}/approvals/requests", json=where, headers=clerk.headers).json()
    client.post(f"{API}/approvals/requests/{second['id']}/approve", json={}, headers=ada.headers)
    assert client.post(post, headers=clerk.headers).status_code == 200
    assert (
        client.post(f"{API}/approvals/requests", json=where, headers=clerk.headers).status_code
        == 409
    )

    # A rule for journal entries covers those too.
    client.put(
        f"{API}/approvals/rules",
        json={"kind": "journal_entry", "min_amount": "500"},
        headers=ada.headers,
    )
    entry = client.post(
        ENTRIES,
        json={
            "entry_date": str(TODAY),
            "description": "Transfer",
            "post": True,
            "lines": [
                {"account_id": codes["1000"], "debit": "600", "credit": "0"},
                {"account_id": codes["1010"], "debit": "0", "credit": "600"},
            ],
        },
        headers=ada.headers,
    )
    assert entry.status_code == 409


def test_reminders_and_recurring_invoices(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    clerk = _member(client, ada, "cleo@example.com", "accountant")
    codes = _codes(client, ada)
    headers = ada.headers
    customer = _party(client, ada, "customer", email="pay@globex.example")
    silent = client.post(
        f"{API}/sales/customers", json={"name": "No Mail"}, headers=headers
    ).json()["id"]
    # Due today: with no days of grace, that is already overdue.
    long_ago = str(TODAY)
    for who in (customer, silent):
        _invoice(
            client, ada, who, codes, "500", invoice_date=long_ago, due_date=long_ago, post=True
        )
    rules = f"{API}/automation/rules"
    reminder = {
        "name": "Overdue",
        "config": {
            "kind": "invoice_reminder",
            "days_overdue": 0,
            "repeat_days": 14,
            "message": "Please pay.",
        },
    }
    assert client.post(rules, json=reminder, headers=clerk.headers).status_code == 403
    rule = client.post(rules, json=reminder, headers=headers)
    assert rule.status_code == 201, rule.text
    assert client.post(rules, json=reminder, headers=headers).status_code == 409
    run = f"{rules}/{rule.json()['id']}/run"
    mail.outbox.clear()
    first = client.post(run, headers=headers).json()["result"]
    assert first == "Sent 1 reminder. 1 overdue invoice is for a customer with no email address."
    assert [email.to for email in mail.outbox] == ["pay@globex.example"]
    assert "500.00 is still to pay" in mail.outbox[0].body and "Please pay." in mail.outbox[0].body
    # The same invoice is not reminded about again until the waiting time has passed.
    assert client.post(run, headers=headers).json()["result"].startswith("Sent 0 reminders.")

    # A monthly invoice that started two months ago: three copies are due by today.
    source = _invoice(client, ada, customer, codes, "100", post=True).json()
    recurring = {
        "name": "Retainer",
        "config": {
            "kind": "recurring_invoice",
            "source_invoice_id": source["id"],
            "frequency": "monthly",
            "next_date": str(TODAY.replace(day=1)),
            "post": True,
        },
    }
    bad = {**recurring, "config": {**recurring["config"], "source_invoice_id": 999999}}
    assert client.post(rules, json=bad, headers=headers).status_code == 422
    made = client.post(rules, json=recurring, headers=headers).json()
    before = client.get(f"{API}/sales/invoices", headers=headers).json()["total"]
    result = client.post(f"{rules}/{made['id']}/run", headers=headers).json()["result"]
    assert result == "Made 1 invoice, posted 1."
    assert client.get(f"{API}/sales/invoices", headers=headers).json()["total"] == before + 1
    after = next(
        row for row in client.get(rules, headers=headers).json() if row["id"] == made["id"]
    )
    assert after["config"]["next_date"] > str(TODAY)
    assert (
        "Nothing is due until"
        in client.post(f"{rules}/{made['id']}/run", headers=headers).json()["result"]
    )
    assert client.delete(f"{rules}/{made['id']}", headers=headers).status_code == 204


def test_a_customer_portal_shows_their_invoices_and_takes_payment(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    viewer = _member(client, ada, "vera@example.com", "viewer")
    codes = _codes(client, ada)
    headers = ada.headers
    customer = _party(client, ada, "customer")
    other = client.post(f"{API}/sales/customers", json={"name": "Other"}, headers=headers).json()[
        "id"
    ]
    invoice = _invoice(client, ada, customer, codes, "250", post=True).json()
    theirs = _invoice(client, ada, other, codes, "999", post=True).json()

    link_body = {"party_kind": "customer", "party_id": customer}
    assert (
        client.post(f"{API}/portal-links", json=link_body, headers=viewer.headers).status_code
        == 403
    )
    created = client.post(f"{API}/portal-links", json=link_body, headers=headers)
    assert created.status_code == 201, created.text
    token = created.json()["url"].rsplit("/", 1)[1]
    assert [
        row["party_name"] for row in client.get(f"{API}/portal-links", headers=headers).json()
    ] == ["Globex"]

    # The portal needs no sign-in, and shows this customer's documents only.
    portal = client.get(f"{API}/portal/{token}")
    assert portal.status_code == 200, portal.text
    view = portal.json()
    assert (view["party_name"], view["can_pay"]) == ("Globex", False)
    assert [(row["id"], row["balance"]) for row in view["documents"]] == [
        (invoice["id"], "250.0000")
    ]
    assert client.get(f"{API}/portal/not-a-real-token").status_code == 404
    pdf = client.get(f"{API}/portal/{token}/invoices/{invoice['id']}/pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    assert client.get(f"{API}/portal/{token}/invoices/{theirs['id']}/pdf").status_code == 404
    pay = f"{API}/portal/{token}/invoices/{invoice['id']}/pay"
    assert client.post(pay).status_code == 409

    # Online payment through the test provider.
    settings = {
        "provider": "fake",
        "is_enabled": True,
        "deposit_account_id": codes["1010"],
        "webhook_secret": "whsec_test",
    }
    assert (
        client.put(f"{API}/gateway/settings", json=settings, headers=viewer.headers).status_code
        == 403
    )
    assert (
        client.put(
            f"{API}/gateway/settings",
            json={**settings, "deposit_account_id": None},
            headers=headers,
        ).status_code
        == 422
    )
    saved = client.put(f"{API}/gateway/settings", json=settings, headers=headers)
    assert saved.status_code == 200, saved.text
    assert (saved.json()["has_webhook_secret"], "whsec" in saved.text) == (True, False)
    company_id = int(saved.json()["webhook_url"].rsplit("/", 1)[1])
    checkout = client.post(pay)
    assert checkout.status_code == 200, checkout.text
    reference = checkout.json()["url"].split("ref=")[1].split("&")[0]

    # A notification that is not signed is refused; a signed one records the payment once.
    hook = f"{API}/gateway/webhooks/{company_id}"
    body = json.dumps({"reference": reference, "paid": True}).encode()
    assert client.post(hook, content=body, headers={"X-Signature": "wrong"}).status_code == 400
    signature = hmac.new(b"whsec_test", body, hashlib.sha256).hexdigest()
    first = client.post(hook, content=body, headers={"X-Signature": signature})
    assert (first.status_code, first.json()) == (200, {"recorded": True})
    assert client.post(hook, content=body, headers={"X-Signature": signature}).json() == {
        "recorded": False
    }
    assert client.get(f"{API}/portal/{token}").json()["documents"][0]["balance"] == "0.0000"
    assert (_balances(client, ada)["1010"], _balances(client, ada).get("1100", "0.0000")) == (
        "250.0000",
        "999.0000",
    )
    assert client.post(pay).status_code == 409

    # The test provider's own button pays too, and a revoked link stops working.
    second = _invoice(client, ada, customer, codes, "40", post=True).json()
    url = client.post(f"{API}/portal/{token}/invoices/{second['id']}/pay").json()["url"]
    done = client.post(
        f"{API}/gateway/test/{company_id}/complete",
        json={"reference": url.split("ref=")[1].split("&")[0]},
    )
    assert done.json() == {"recorded": True}
    link_id = created.json()["id"]
    assert client.delete(f"{API}/portal-links/{link_id}", headers=headers).status_code == 204
    assert client.get(f"{API}/portal/{token}").status_code == 404


def test_a_vendor_portal_shows_their_bills(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    codes = _codes(client, ada)
    vendor = _party(client, ada, "vendor")
    client.post(
        f"{API}/purchases/bills",
        json={
            "vendor_id": vendor,
            "bill_date": str(TODAY),
            "reference": "V-77",
            "post": True,
            "lines": [{"description": "Paper", "unit_price": "80", "account_id": codes["6300"]}],
        },
        headers=ada.headers,
    )
    created = client.post(
        f"{API}/portal-links",
        json={"party_kind": "vendor", "party_id": vendor, "expires_in_days": 30},
        headers=ada.headers,
    ).json()
    view = client.get(f"{API}/portal/{created['url'].rsplit('/', 1)[1]}").json()
    assert (view["party_kind"], view["can_pay"]) == ("vendor", False)
    assert [(row["reference"], row["balance"]) for row in view["documents"]] == [
        ("V-77", "80.0000")
    ]


def test_stripe_notifications_are_checked() -> None:
    provider = StripeProvider()
    body = json.dumps(
        {
            "type": "checkout.session.completed",
            "data": {"object": {"id": "cs_1", "payment_status": "paid"}},
        }
    ).encode()

    def header(timestamp: int, secret: str = "whsec") -> dict[str, str]:
        signed = hmac.new(
            secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256
        ).hexdigest()
        return {"stripe-signature": f"t={timestamp},v1={signed}"}

    now = int(time.time())
    event = provider.read_event(header(now), body, "whsec")
    assert event is not None and (event.reference, event.paid) == ("cs_1", True)
    for bad in (header(now, "other"), header(now - 3600), {}):
        with pytest.raises(ProviderError):
            provider.read_event(bad, body, "whsec")
    other = json.dumps({"type": "charge.refunded"}).encode()
    signed = hmac.new(b"whsec", f"{now}.".encode() + other, hashlib.sha256).hexdigest()
    assert provider.read_event({"stripe-signature": f"t={now},v1={signed}"}, other, "whsec") is None
