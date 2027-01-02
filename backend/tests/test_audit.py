import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, delete, select, update
from sqlalchemy.orm import Session

from app.audit.models import AuditLog, AuditLogImmutableError
from tests.helpers import Account, register

AUDIT = "/api/v1/organisations/current/audit-log"
MEMBERS = "/api/v1/organisations/current/members"


def test_changes_are_recorded_with_who_and_what(client: TestClient) -> None:
    owner = register(client, "owner@example.com", "Acme")
    bob = register(client, "bob@example.com", "Bob Co")
    member = client.post(
        MEMBERS, json={"email": bob.email, "role": "clerk"}, headers=owner.headers
    ).json()
    client.patch(f"{MEMBERS}/{member['id']}", json={"role": "admin"}, headers=owner.headers)
    client.patch("/api/v1/organisations/current", json={"name": "Acme Ltd"}, headers=owner.headers)
    client.delete(f"{MEMBERS}/{member['id']}", headers=owner.headers)

    page = client.get(AUDIT, headers=owner.headers).json()
    assert [entry["action"] for entry in page["items"]] == [
        "member.removed",
        "organisation.updated",
        "member.role_changed",
        "member.added",
        "organisation.created",
    ]
    assert page["next_before_id"] is None
    assert {entry["actor_email"] for entry in page["items"]} == {"owner@example.com"}

    role_change = page["items"][2]
    assert role_change["changes"]["role"] == {"from": "clerk", "to": "admin"}
    assert role_change["entity_type"] == "membership"
    assert page["items"][1]["changes"] == {"name": {"from": "Acme", "to": "Acme Ltd"}}
    assert page["items"][0]["created_at"].endswith(("Z", "+00:00"))


def test_audit_log_shows_only_the_active_organisation(client: TestClient) -> None:
    ada = register(client, "ada@example.com", "Ada Co")
    bob = register(client, "bob@example.com", "Bob Co")
    client.patch("/api/v1/organisations/current", json={"name": "Bob Renamed"}, headers=bob.headers)

    ada_actions = [e["action"] for e in client.get(AUDIT, headers=ada.headers).json()["items"]]
    assert ada_actions == ["organisation.created"]


def test_audit_log_needs_admin(client: TestClient) -> None:
    owner = register(client, "owner@example.com")
    viewer = register(client, "viewer@example.com", "Viewer Co")
    client.post(MEMBERS, json={"email": viewer.email, "role": "accountant"}, headers=owner.headers)
    viewer_here = Account(viewer.email, viewer.token, owner.organisation_id)
    assert client.get(AUDIT, headers=viewer_here.headers).status_code == 403


def test_audit_log_pages_from_newest_to_oldest(client: TestClient) -> None:
    owner = register(client, "owner@example.com", "Name 0")
    for number in range(1, 5):
        client.patch(
            "/api/v1/organisations/current", json={"name": f"Name {number}"}, headers=owner.headers
        )

    first = client.get(AUDIT, params={"limit": 2}, headers=owner.headers).json()
    second = client.get(
        AUDIT, params={"limit": 2, "before_id": first["next_before_id"]}, headers=owner.headers
    ).json()
    third = client.get(
        AUDIT, params={"limit": 2, "before_id": second["next_before_id"]}, headers=owner.headers
    ).json()

    ids = [e["id"] for page in (first, second, third) for e in page["items"]]
    assert len(ids) == 5
    assert ids == sorted(ids, reverse=True)
    assert third["next_before_id"] is None


def test_sign_in_events_are_recorded(client: TestClient, engine: Engine) -> None:
    account = register(client, "ada@example.com")
    client.post("/api/v1/auth/login", json={"email": account.email, "password": "wrong password"})
    client.post(
        "/api/v1/auth/login", json={"email": account.email, "password": "a long test passphrase"}
    )
    client.post("/api/v1/auth/logout")

    with Session(engine) as session:
        actions = session.scalars(
            select(AuditLog.action).where(AuditLog.tenant_id.is_(None)).order_by(AuditLog.id)
        ).all()
    assert actions == ["auth.registered", "auth.login_failed", "auth.login", "auth.logout"]


def test_audit_entries_cannot_be_changed_or_deleted(client: TestClient, engine: Engine) -> None:
    register(client, "ada@example.com")
    with Session(engine) as session:
        entry = session.scalars(select(AuditLog)).first()
        assert entry is not None

        entry.action = "tampered"
        with pytest.raises(AuditLogImmutableError):
            session.flush()
        session.rollback()

        session.delete(entry)
        with pytest.raises(AuditLogImmutableError):
            session.flush()
        session.rollback()

        with pytest.raises(AuditLogImmutableError):
            session.execute(update(AuditLog).values(action="tampered"))
        with pytest.raises(AuditLogImmutableError):
            session.execute(delete(AuditLog))
