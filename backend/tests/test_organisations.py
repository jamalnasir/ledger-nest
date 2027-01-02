from fastapi.testclient import TestClient

from tests.helpers import Account, register

MEMBERS = "/api/v1/organisations/current/members"


def _add(client: TestClient, admin: Account, email: str, role: str) -> dict[str, object]:
    response = client.post(MEMBERS, json={"email": email, "role": role}, headers=admin.headers)
    assert response.status_code == 201, response.text
    return response.json()  # type: ignore[no-any-return]


def _as_member_of(account: Account, organisation: Account) -> Account:
    """`account` acting inside `organisation`'s organisation."""
    return Account(account.email, account.token, organisation.organisation_id)


def test_create_and_list_organisations(client: TestClient) -> None:
    ada = register(client, "ada@example.com", "First Co")
    created = client.post(
        "/api/v1/organisations",
        json={"name": "Second Co", "base_currency": "EUR"},
        headers=ada.bearer,
    )
    assert created.status_code == 201
    assert created.json()["role"] == "owner"

    listed = client.get("/api/v1/organisations", headers=ada.bearer).json()
    assert [(o["name"], o["base_currency"]) for o in listed] == [
        ("First Co", "USD"),
        ("Second Co", "EUR"),
    ]
    assert listed[0]["slug"] != listed[1]["slug"]


def test_users_only_see_their_own_organisations(client: TestClient) -> None:
    ada = register(client, "ada@example.com", "Ada Co")
    bob = register(client, "bob@example.com", "Bob Co")
    assert [o["name"] for o in client.get("/api/v1/organisations", headers=ada.bearer).json()] == [
        "Ada Co"
    ]
    assert [o["name"] for o in client.get("/api/v1/organisations", headers=bob.bearer).json()] == [
        "Bob Co"
    ]


def test_another_organisation_cannot_be_entered(client: TestClient) -> None:
    ada = register(client, "ada@example.com", "Ada Co")
    bob = register(client, "bob@example.com", "Bob Co")
    intruder = _as_member_of(ada, bob)

    for path in (
        "/api/v1/organisations/current",
        MEMBERS,
        "/api/v1/organisations/current/audit-log",
    ):
        assert client.get(path, headers=intruder.headers).status_code == 403, path
    rename = client.patch(
        "/api/v1/organisations/current", json={"name": "Hacked"}, headers=intruder.headers
    )
    assert rename.status_code == 403
    # An organisation that does not exist gives the same answer as one you are not in.
    missing = Account(ada.email, ada.token, 999_999)
    assert client.get("/api/v1/organisations/current", headers=missing.headers).status_code == 403
    # Without the header there is no organisation to act in.
    assert client.get("/api/v1/organisations/current", headers=ada.bearer).status_code == 422


def test_rename_needs_admin(client: TestClient) -> None:
    owner = register(client, "owner@example.com")
    clerk = register(client, "clerk@example.com", "Clerk Own Co")
    _add(client, owner, clerk.email, "clerk")
    clerk_here = _as_member_of(clerk, owner)

    denied = client.patch(
        "/api/v1/organisations/current", json={"name": "Nope"}, headers=clerk_here.headers
    )
    assert denied.status_code == 403
    renamed = client.patch(
        "/api/v1/organisations/current", json={"name": "Renamed Ltd"}, headers=owner.headers
    )
    assert renamed.status_code == 200
    assert renamed.json()["name"] == "Renamed Ltd"
    assert client.get("/api/v1/organisations/current", headers=clerk_here.headers).json() == {
        **renamed.json(),
        "role": "clerk",
        "permissions": dict.fromkeys(
            ("ledger", "sales", "purchases", "inventory", "banking", "reports"), "draft"
        ),
    }


def test_adding_members(client: TestClient) -> None:
    owner = register(client, "owner@example.com")
    bob = register(client, "bob@example.com", "Bob Co")

    member = _add(client, owner, "BOB@example.com", "accountant")
    assert member["email"] == "bob@example.com"
    assert member["role"] == "accountant"

    again = client.post(MEMBERS, json={"email": bob.email, "role": "viewer"}, headers=owner.headers)
    assert again.status_code == 409
    unknown = client.post(
        MEMBERS, json={"email": "nobody@example.com", "role": "viewer"}, headers=owner.headers
    )
    assert unknown.status_code == 404

    members = client.get(MEMBERS, headers=owner.headers).json()
    assert sorted((m["email"], m["role"]) for m in members) == [
        ("bob@example.com", "accountant"),
        ("owner@example.com", "owner"),
    ]
    # Bob now sees both organisations.
    assert len(client.get("/api/v1/organisations", headers=bob.bearer).json()) == 2


def test_roles_below_admin_cannot_manage_members(client: TestClient) -> None:
    owner = register(client, "owner@example.com")
    carol = register(client, "carol@example.com", "Carol Co")
    dave = register(client, "dave@example.com", "Dave Co")
    carol_member = _add(client, owner, carol.email, "accountant")
    dave_member = _add(client, owner, dave.email, "viewer")
    carol_here = _as_member_of(carol, owner)

    assert client.get(MEMBERS, headers=carol_here.headers).status_code == 403
    add = client.post(
        MEMBERS, json={"email": dave.email, "role": "viewer"}, headers=carol_here.headers
    )
    assert add.status_code == 403
    promote_self = client.patch(
        f"{MEMBERS}/{carol_member['id']}", json={"role": "admin"}, headers=carol_here.headers
    )
    assert promote_self.status_code == 403
    remove_other = client.delete(f"{MEMBERS}/{dave_member['id']}", headers=carol_here.headers)
    assert remove_other.status_code == 403


def test_only_owners_manage_owners(client: TestClient) -> None:
    owner = register(client, "owner@example.com")
    admin = register(client, "admin@example.com", "Admin Co")
    eve = register(client, "eve@example.com", "Eve Co")
    admin_member = _add(client, owner, admin.email, "admin")
    eve_member = _add(client, owner, eve.email, "viewer")
    admin_here = _as_member_of(admin, owner)
    owner_member_id = next(
        m["id"] for m in client.get(MEMBERS, headers=owner.headers).json() if m["role"] == "owner"
    )

    # An admin can change ordinary roles...
    ok = client.patch(
        f"{MEMBERS}/{eve_member['id']}", json={"role": "clerk"}, headers=admin_here.headers
    )
    assert ok.status_code == 200
    # ...but cannot create an owner, promote to owner, demote an owner or remove one.
    attempts = [
        client.post(
            MEMBERS, json={"email": eve.email, "role": "owner"}, headers=admin_here.headers
        ),
        client.patch(
            f"{MEMBERS}/{admin_member['id']}", json={"role": "owner"}, headers=admin_here.headers
        ),
        client.patch(
            f"{MEMBERS}/{owner_member_id}", json={"role": "viewer"}, headers=admin_here.headers
        ),
        client.delete(f"{MEMBERS}/{owner_member_id}", headers=admin_here.headers),
    ]
    assert [r.status_code for r in attempts] == [403, 403, 403, 403]


def test_the_last_owner_cannot_be_removed_or_demoted(client: TestClient) -> None:
    owner = register(client, "owner@example.com")
    bob = register(client, "bob@example.com", "Bob Co")
    bob_member = _add(client, owner, bob.email, "admin")
    owner_member_id = next(
        m["id"] for m in client.get(MEMBERS, headers=owner.headers).json() if m["role"] == "owner"
    )

    demote = client.patch(
        f"{MEMBERS}/{owner_member_id}", json={"role": "admin"}, headers=owner.headers
    )
    leave = client.delete(f"{MEMBERS}/{owner_member_id}", headers=owner.headers)
    assert (demote.status_code, leave.status_code) == (409, 409)

    # After a second owner exists, the first may step down.
    promote = client.patch(
        f"{MEMBERS}/{bob_member['id']}", json={"role": "owner"}, headers=owner.headers
    )
    assert promote.status_code == 200
    assert client.delete(f"{MEMBERS}/{owner_member_id}", headers=owner.headers).status_code == 204
    assert client.get("/api/v1/organisations/current", headers=owner.headers).status_code == 403


def test_members_can_leave_and_admins_can_remove(client: TestClient) -> None:
    owner = register(client, "owner@example.com")
    bob = register(client, "bob@example.com", "Bob Co")
    carol = register(client, "carol@example.com", "Carol Co")
    bob_member = _add(client, owner, bob.email, "viewer")
    carol_member = _add(client, owner, carol.email, "viewer")
    bob_here = _as_member_of(bob, owner)

    assert (
        client.delete(f"{MEMBERS}/{bob_member['id']}", headers=bob_here.headers).status_code == 204
    )
    assert client.get("/api/v1/organisations/current", headers=bob_here.headers).status_code == 403
    assert (
        client.delete(f"{MEMBERS}/{carol_member['id']}", headers=owner.headers).status_code == 204
    )
    assert len(client.get(MEMBERS, headers=owner.headers).json()) == 1


def test_member_ids_from_another_organisation_are_not_found(client: TestClient) -> None:
    ada = register(client, "ada@example.com", "Ada Co")
    bob = register(client, "bob@example.com", "Bob Co")
    bob_member_id = client.get(MEMBERS, headers=bob.headers).json()[0]["id"]

    change = client.patch(
        f"{MEMBERS}/{bob_member_id}", json={"role": "viewer"}, headers=ada.headers
    )
    remove = client.delete(f"{MEMBERS}/{bob_member_id}", headers=ada.headers)
    assert (change.status_code, remove.status_code) == (404, 404)
    assert client.get(MEMBERS, headers=bob.headers).json()[0]["role"] == "owner"
