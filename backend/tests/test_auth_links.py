"""Password reset, email confirmation and invitations."""

import re
from datetime import timedelta

from fastapi.testclient import TestClient
from sqlalchemy import update
from sqlalchemy.orm import Session

from app.auth.models import OneTimeToken
from app.core import mail
from app.core.db import utcnow
from app.tenancy.models import Invitation
from tests.helpers import PASSWORD, Account, register

RESET = "/api/v1/auth/password-reset"
VERIFY = "/api/v1/auth/verify-email"
INVITATIONS = "/api/v1/organisations/current/invitations"
NEW_PASSWORD = "a brand new passphrase"


def _token(email: mail.Email) -> str:
    found = re.search(r"token=(\S+)", email.body)
    assert found is not None, email.body
    return found.group(1)


def _last_email(to: str) -> mail.Email:
    return next(email for email in reversed(mail.outbox) if email.to == to)


def _login(client: TestClient, email: str, password: str) -> int:
    return client.post(
        "/api/v1/auth/login", json={"email": email, "password": password}
    ).status_code


def _me(client: TestClient, account: Account) -> dict[str, object]:
    return client.get("/api/v1/auth/me", headers=account.bearer).json()  # type: ignore[no-any-return]


def test_password_reset(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    mail.outbox.clear()

    # The answer does not show whether the address has an account.
    unknown = client.post(f"{RESET}/request", json={"email": "nobody@example.com"})
    known = client.post(f"{RESET}/request", json={"email": "Ada@Example.com"})
    assert (unknown.status_code, known.status_code) == (202, 202)
    assert unknown.json() == known.json()
    (email,) = mail.outbox
    assert (email.to, email.subject) == ("ada@example.com", "Set a new LedgerNest password")
    assert "http://localhost:8080/reset-password?token=" in email.body
    token = _token(email)

    too_short = client.post(f"{RESET}/confirm", json={"token": token, "password": "short"})
    assert too_short.status_code == 422
    wrong = client.post(f"{RESET}/confirm", json={"token": "nonsense", "password": NEW_PASSWORD})
    assert wrong.status_code == 400
    done = client.post(f"{RESET}/confirm", json={"token": token, "password": NEW_PASSWORD})
    assert done.status_code == 200, done.text

    assert _login(client, ada.email, PASSWORD) == 401
    assert _login(client, ada.email, NEW_PASSWORD) == 200
    # The link works once, and resetting confirms the address it was sent to.
    again = client.post(f"{RESET}/confirm", json={"token": token, "password": "another passphrase"})
    assert again.status_code == 400
    assert _me(client, ada)["user"]["email_verified"] is True  # type: ignore[index]


def test_a_password_reset_signs_out_other_sessions(client: TestClient) -> None:
    register(client, "ada@example.com")  # the client now holds Ada's refresh cookie
    client.post(f"{RESET}/request", json={"email": "ada@example.com"})
    token = _token(_last_email("ada@example.com"))
    assert client.post("/api/v1/auth/refresh").status_code == 200
    client.post(f"{RESET}/confirm", json={"token": token, "password": NEW_PASSWORD})
    assert client.post("/api/v1/auth/refresh").status_code == 401


def test_reset_links_expire_and_replace_each_other(client: TestClient, session: Session) -> None:
    register(client, "ada@example.com")
    client.post(f"{RESET}/request", json={"email": "ada@example.com"})
    first = _token(_last_email("ada@example.com"))
    client.post(f"{RESET}/request", json={"email": "ada@example.com"})
    second = _token(_last_email("ada@example.com"))

    # Asking again makes the earlier link stop working.
    stale = client.post(f"{RESET}/confirm", json={"token": first, "password": NEW_PASSWORD})
    assert stale.status_code == 400
    session.execute(
        update(OneTimeToken)
        .where(OneTimeToken.used_at.is_(None))
        .values(expires_at=utcnow() - timedelta(minutes=1))
    )
    session.commit()
    expired = client.post(f"{RESET}/confirm", json={"token": second, "password": NEW_PASSWORD})
    assert expired.status_code == 400

    # A third request within the hour is refused.
    assert client.post(f"{RESET}/request", json={"email": "ada@example.com"}).status_code == 202
    limited = client.post(f"{RESET}/request", json={"email": "ada@example.com"})
    assert limited.status_code == 429


def test_email_confirmation(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    assert _me(client, ada)["user"]["email_verified"] is False  # type: ignore[index]
    (email,) = mail.outbox
    assert email.subject == "Confirm your email address for LedgerNest"

    assert client.post(f"{VERIFY}/request").status_code == 401
    resent = client.post(f"{VERIFY}/request", headers=ada.bearer)
    assert resent.status_code == 202
    first, second = (_token(e) for e in mail.outbox)
    assert client.post(f"{VERIFY}/confirm", json={"token": first}).status_code == 400
    assert client.post(f"{VERIFY}/confirm", json={"token": second}).status_code == 200
    assert _me(client, ada)["user"]["email_verified"] is True  # type: ignore[index]

    # Nothing more is sent once the address is confirmed.
    assert client.post(f"{VERIFY}/request", headers=ada.bearer).status_code == 202
    assert len(mail.outbox) == 2
    # A reset link cannot be used to confirm, nor the other way round.
    client.post(f"{RESET}/request", json={"email": "ada@example.com"})
    reset = _token(_last_email("ada@example.com"))
    assert client.post(f"{VERIFY}/confirm", json={"token": reset}).status_code == 400


def _invite(
    client: TestClient, account: Account, email: str, role: str = "clerk"
) -> dict[str, str]:
    response = client.post(
        INVITATIONS, json={"email": email, "role": role}, headers=account.headers
    )
    assert response.status_code == 201, response.text
    return response.json()  # type: ignore[no-any-return]


def test_inviting_someone_without_an_account(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    invited = _invite(client, ada, "New.Person@Example.com", "accountant")
    assert invited["email"] == "new.person@example.com"
    email = _last_email("new.person@example.com")
    assert email.subject == "Ada invited you to Acme Ltd on LedgerNest"
    token = _token(email)
    assert invited["accept_url"] == f"http://localhost:8080/accept-invitation?token={token}"
    pending = client.get(INVITATIONS, headers=ada.headers).json()
    assert [(i["email"], i["role"]) for i in pending] == [("new.person@example.com", "accountant")]

    info = client.get(f"/api/v1/organisations/invitations/{token}").json()
    assert info == {
        "organisation_name": "Acme Ltd",
        "email": "new.person@example.com",
        "role": "accountant",
        "account_exists": False,
    }
    # The invitation is for one address only.
    other = {"email": "else@example.com", "password": PASSWORD, "full_name": "Someone Else"}
    refused = client.post("/api/v1/auth/register", json={**other, "invitation_token": token})
    assert refused.status_code == 403
    assert _login(client, "else@example.com", PASSWORD) == 401  # nothing was created

    joined = client.post(
        "/api/v1/auth/register",
        json={
            "email": "new.person@example.com",
            "password": PASSWORD,
            "full_name": "New Person",
            "invitation_token": token,
        },
    )
    assert joined.status_code == 201, joined.text
    bearer = {"Authorization": f"Bearer {joined.json()['access_token']}"}
    me = client.get("/api/v1/auth/me", headers=bearer).json()
    # They join the organisation they were invited to, with no organisation of their own,
    # and the address counts as confirmed: the link was sent to it.
    assert [(o["name"], o["role"]) for o in me["organisations"]] == [("Acme Ltd", "accountant")]
    assert me["user"]["email_verified"] is True

    assert client.get(INVITATIONS, headers=ada.headers).json() == []
    assert client.get(f"/api/v1/organisations/invitations/{token}").status_code == 404
    already = client.post(
        INVITATIONS, json={"email": "new.person@example.com", "role": "viewer"}, headers=ada.headers
    )
    assert already.status_code == 409
    # Signing up without an invitation still needs an organisation name.
    assert client.post("/api/v1/auth/register", json=other).status_code == 422


def test_inviting_someone_with_an_account(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    bob = register(client, "bob@example.com", "Bob & Co")
    eve = register(client, "eve@example.com", "Eve Inc")
    token = _token(_last_email_for_invitation(client, ada, "bob@example.com"))

    assert client.get(f"/api/v1/organisations/invitations/{token}").json()["account_exists"] is True
    accept = "/api/v1/organisations/invitations/accept"
    assert client.post(accept, json={"token": token}).status_code == 401
    assert client.post(accept, json={"token": token}, headers=eve.bearer).status_code == 403
    accepted = client.post(accept, json={"token": token}, headers=bob.bearer)
    assert accepted.status_code == 200, accepted.text
    assert (accepted.json()["name"], accepted.json()["role"]) == ("Acme Ltd", "clerk")
    assert client.post(accept, json={"token": token}, headers=bob.bearer).status_code == 404
    organisations = _me(client, bob)["organisations"]
    assert sorted(o["name"] for o in organisations) == ["Acme Ltd", "Bob & Co"]  # type: ignore[attr-defined]


def _last_email_for_invitation(client: TestClient, account: Account, email: str) -> mail.Email:
    _invite(client, account, email)
    return _last_email(email)


def test_invitation_rules(client: TestClient, session: Session) -> None:
    ada = register(client, "ada@example.com")
    first = _token(_last_email_for_invitation(client, ada, "new@example.com"))
    second_invitation = _invite(client, ada, "new@example.com", "viewer")
    second = _token(_last_email("new@example.com"))

    # A new invitation to the same address replaces the earlier one.
    assert client.get(f"/api/v1/organisations/invitations/{first}").status_code == 404
    assert client.get(f"/api/v1/organisations/invitations/{second}").json()["role"] == "viewer"
    assert len(client.get(INVITATIONS, headers=ada.headers).json()) == 1

    revoked = client.delete(f"{INVITATIONS}/{second_invitation['id']}", headers=ada.headers)
    assert revoked.status_code == 204
    assert client.get(f"/api/v1/organisations/invitations/{second}").status_code == 404
    assert client.get(INVITATIONS, headers=ada.headers).json() == []

    third = _token(_last_email_for_invitation(client, ada, "new@example.com"))
    session.execute(update(Invitation).values(expires_at=utcnow() - timedelta(minutes=1)))
    session.commit()
    assert client.get(f"/api/v1/organisations/invitations/{third}").status_code == 404

    # Only admins invite, only an owner invites an owner, and other organisations' admins
    # cannot touch these invitations.
    admin = register(client, "adam@example.com", "Adam own co")
    member = {"email": "adam@example.com", "role": "admin"}
    client.post("/api/v1/organisations/current/members", json=member, headers=ada.headers)
    as_admin = Account(admin.email, admin.token, ada.organisation_id)
    owner_invite = {"email": "x@example.com", "role": "owner"}
    assert client.post(INVITATIONS, json=owner_invite, headers=as_admin.headers).status_code == 403
    kept = _invite(client, as_admin, "y@example.com")
    assert client.delete(f"{INVITATIONS}/{kept['id']}", headers=admin.headers).status_code == 404
    clerk_invite = {"email": "z@example.com", "role": "clerk"}
    client.post(
        "/api/v1/organisations/current/members",
        json={"email": "adam@example.com", "role": "clerk"},
        headers=ada.headers,
    )
    assert client.post(INVITATIONS, json=clerk_invite, headers=as_admin.headers).status_code == 201
