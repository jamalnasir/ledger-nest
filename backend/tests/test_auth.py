from datetime import timedelta

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select, update
from sqlalchemy.orm import Session

from app.auth import router as auth_router
from app.auth.models import RefreshToken, User
from app.main import app
from tests.helpers import PASSWORD, register

COOKIE = auth_router.REFRESH_COOKIE


def _refresh_with(cookie_value: str):  # type: ignore[no-untyped-def]
    """Calls /refresh with an explicit cookie, from a client with an empty cookie jar."""
    return TestClient(app).post(
        "/api/v1/auth/refresh", headers={"Cookie": f"{COOKIE}={cookie_value}"}
    )


def test_register_signs_in_and_creates_an_organisation(client: TestClient) -> None:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "Ada@Example.com",
            "password": PASSWORD,
            "full_name": "Ada Lovelace",
            "organisation_name": "Analytical Engines",
            "base_currency": "GBP",
        },
    )
    assert response.status_code == 201
    body = response.json()
    assert body["user"]["email"] == "ada@example.com"
    assert body["token_type"] == "bearer"

    set_cookie = response.headers["set-cookie"]
    assert "HttpOnly" in set_cookie
    assert "SameSite=strict" in set_cookie
    assert "Path=/api/v1/auth" in set_cookie

    me = client.get(
        "/api/v1/auth/me", headers={"Authorization": f"Bearer {body['access_token']}"}
    ).json()
    assert [(o["name"], o["role"], o["base_currency"]) for o in me["organisations"]] == [
        ("Analytical Engines", "owner", "GBP")
    ]


def test_register_rejects_a_duplicate_email(client: TestClient) -> None:
    register(client, "ada@example.com")
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "ADA@example.com",
            "password": PASSWORD,
            "full_name": "Ada",
            "organisation_name": "Other",
        },
    )
    assert response.status_code == 409


@pytest.mark.parametrize(
    "change",
    [
        {"password": "short"},
        {"email": "not-an-email"},
        {"base_currency": "usd"},
        {"full_name": " "},
    ],
)
def test_register_validates_input(client: TestClient, change: dict[str, str]) -> None:
    payload = {
        "email": "ada@example.com",
        "password": PASSWORD,
        "full_name": "Ada",
        "organisation_name": "Acme",
    }
    assert client.post("/api/v1/auth/register", json=payload | change).status_code == 422


def test_login(client: TestClient) -> None:
    register(client, "ada@example.com")
    response = client.post(
        "/api/v1/auth/login", json={"email": "ADA@example.com", "password": PASSWORD}
    )
    assert response.status_code == 200
    assert response.json()["user"]["email"] == "ada@example.com"


def test_login_failures_look_the_same(client: TestClient) -> None:
    register(client, "ada@example.com")
    wrong_password = client.post(
        "/api/v1/auth/login", json={"email": "ada@example.com", "password": "not the password"}
    )
    unknown_email = client.post(
        "/api/v1/auth/login", json={"email": "nobody@example.com", "password": PASSWORD}
    )
    assert wrong_password.status_code == unknown_email.status_code == 401
    assert wrong_password.json() == unknown_email.json()
    assert "set-cookie" not in wrong_password.headers


def test_deactivated_user_is_locked_out(client: TestClient, engine: Engine) -> None:
    account = register(client, "ada@example.com")
    refresh_cookie = client.cookies[COOKIE]
    with Session(engine) as session:
        session.execute(update(User).values(is_active=False))
        session.commit()

    assert client.get("/api/v1/auth/me", headers=account.bearer).status_code == 401
    login = client.post("/api/v1/auth/login", json={"email": account.email, "password": PASSWORD})
    assert login.status_code == 401
    assert _refresh_with(refresh_cookie).status_code == 401


@pytest.mark.parametrize("header", [None, "Bearer not-a-token", "Basic abc"])
def test_protected_endpoints_need_a_valid_token(client: TestClient, header: str | None) -> None:
    headers = {"Authorization": header} if header else {}
    assert client.get("/api/v1/auth/me", headers=headers).status_code == 401
    assert client.get("/api/v1/organisations", headers=headers).status_code == 401


def test_a_token_signed_with_another_key_is_rejected(client: TestClient) -> None:
    import jwt

    from app.core.db import utcnow

    forged = jwt.encode(
        {"sub": "1", "typ": "access", "exp": utcnow() + timedelta(minutes=5)},
        "some-other-key-that-is-long-enough-for-hs256",
        algorithm="HS256",
    )
    register(client, "ada@example.com")
    response = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {forged}"})
    assert response.status_code == 401


def test_refresh_rotates_the_cookie(client: TestClient) -> None:
    register(client, "ada@example.com")
    first_cookie = client.cookies[COOKIE]

    response = client.post("/api/v1/auth/refresh")
    assert response.status_code == 200
    assert client.cookies[COOKIE] != first_cookie
    token = response.json()["access_token"]
    assert (
        client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code
        == 200
    )


def test_refresh_without_a_cookie_fails(client: TestClient) -> None:
    assert client.post("/api/v1/auth/refresh").status_code == 401
    assert _refresh_with("made-up-token").status_code == 401


def test_reusing_an_old_refresh_token_ends_the_whole_session(
    client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(auth_router, "REUSE_GRACE", timedelta(seconds=-1))
    register(client, "ada@example.com")
    stolen = client.cookies[COOKIE]
    assert client.post("/api/v1/auth/refresh").status_code == 200
    current = client.cookies[COOKIE]

    assert _refresh_with(stolen).status_code == 401
    # The legitimate session is ended too, because the family may be compromised.
    assert _refresh_with(current).status_code == 401


def test_a_refresh_token_may_be_reused_within_the_grace_period(client: TestClient) -> None:
    register(client, "ada@example.com")
    first = client.cookies[COOKIE]
    assert client.post("/api/v1/auth/refresh").status_code == 200
    assert _refresh_with(first).status_code == 200


def test_expired_refresh_token_is_rejected(client: TestClient, engine: Engine) -> None:
    from app.core.db import utcnow

    register(client, "ada@example.com")
    with Session(engine) as session:
        session.execute(update(RefreshToken).values(expires_at=utcnow() - timedelta(minutes=1)))
        session.commit()
    assert client.post("/api/v1/auth/refresh").status_code == 401


def test_logout_revokes_the_session(client: TestClient) -> None:
    register(client, "ada@example.com")
    cookie = client.cookies[COOKIE]

    assert client.post("/api/v1/auth/logout").status_code == 204
    assert COOKIE not in client.cookies
    assert _refresh_with(cookie).status_code == 401


def test_refresh_tokens_and_passwords_are_stored_only_as_hashes(
    client: TestClient, engine: Engine
) -> None:
    register(client, "ada@example.com")
    cookie = client.cookies[COOKIE]
    with Session(engine) as session:
        stored = session.scalars(select(RefreshToken.token_hash)).all()
        password_hash = session.scalars(select(User.password_hash)).one()
    assert cookie not in stored
    assert len(stored) == 1
    assert PASSWORD not in password_hash
    assert password_hash.startswith("$argon2id$")
