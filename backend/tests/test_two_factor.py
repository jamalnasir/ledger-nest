"""Two-factor sign-in, sessions and sign-in history."""

from fastapi.testclient import TestClient

from app.auth import two_factor
from tests.helpers import PASSWORD, Account, register

AUTH = "/api/v1/auth"


def _login(client: TestClient, email: str, code: str | None = None) -> object:
    body = {"email": email, "password": PASSWORD}
    if code is not None:
        body["code"] = code
    return client.post(f"{AUTH}/login", json=body)


def _turn_on(client: TestClient, ada: Account) -> tuple[str, list[str]]:
    setup = client.post(f"{AUTH}/two-factor/setup", json={"password": PASSWORD}, headers=ada.bearer)
    assert setup.status_code == 200, setup.text
    secret = setup.json()["secret"]
    assert secret in setup.json()["otpauth_uri"]
    # An earlier step than now, so that the codes for now and next are still unused.
    code = two_factor.code_at(secret, two_factor.current_step() - 1)
    enabled = client.post(f"{AUTH}/two-factor/enable", json={"code": code}, headers=ada.bearer)
    assert enabled.status_code == 200, enabled.text
    return secret, enabled.json()["recovery_codes"]


def test_codes_follow_the_standard() -> None:
    # The test vector of RFC 6238 for SHA-1, cut to six digits.
    secret = "GEZDGNBVGY3TQOJQGEZDGNBVGY3TQOJQ"
    assert two_factor.code_at(secret, 59 // 30) == "287082"
    assert two_factor.matching_step(secret, "287 082", now=59) == 1
    assert two_factor.matching_step(secret, "287082", now=59 + 60) is None
    assert two_factor.decrypt_secret(two_factor.encrypt_secret(secret)) == secret


def test_sign_in_asks_for_a_code_once_it_is_on(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    assert client.get(f"{AUTH}/two-factor", headers=ada.bearer).json() == {
        "enabled": False,
        "recovery_codes_left": 0,
    }
    wrong = client.post(f"{AUTH}/two-factor/setup", json={"password": "no"}, headers=ada.bearer)
    assert wrong.status_code == 403

    # Until a code is confirmed, sign-in works as before.
    setup = client.post(
        f"{AUTH}/two-factor/setup", json={"password": PASSWORD}, headers=ada.bearer
    ).json()
    assert _login(client, ada.email).status_code == 200  # type: ignore[attr-defined]
    bad = client.post(f"{AUTH}/two-factor/enable", json={"code": "000000"}, headers=ada.bearer)
    assert bad.status_code == 422
    assert setup["secret"]

    secret, recovery = _turn_on(client, ada)
    assert len(recovery) == 10
    me = client.get(f"{AUTH}/me", headers=ada.bearer).json()
    assert me["user"]["two_factor_enabled"] is True

    asked = client.post(f"{AUTH}/login", json={"email": ada.email, "password": PASSWORD})
    assert asked.status_code == 401
    assert asked.json()["code"] == "two_factor_required"
    assert "ln_refresh" not in asked.cookies

    refused = client.post(
        f"{AUTH}/login", json={"email": ada.email, "password": PASSWORD, "code": "000000"}
    )
    assert (refused.status_code, refused.json()["code"]) == (401, "two_factor_invalid")

    code = two_factor.code_at(secret, two_factor.current_step())
    body = {"email": ada.email, "password": PASSWORD, "code": code}
    assert client.post(f"{AUTH}/login", json=body).status_code == 200
    # The same code does not work a second time.
    assert client.post(f"{AUTH}/login", json=body).status_code == 401

    # A recovery code works once.
    body["code"] = recovery[0]
    assert client.post(f"{AUTH}/login", json=body).status_code == 200
    assert client.post(f"{AUTH}/login", json=body).status_code == 401
    left = client.get(f"{AUTH}/two-factor", headers=ada.bearer).json()
    assert left == {"enabled": True, "recovery_codes_left": 9}

    off = client.post(f"{AUTH}/two-factor/disable", json={"password": PASSWORD}, headers=ada.bearer)
    assert off.status_code == 200
    assert (
        client.post(f"{AUTH}/login", json={"email": ada.email, "password": PASSWORD}).status_code
        == 200
    )


def test_sessions_can_be_listed_and_ended(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    # A second browser signs in; the test client now holds its cookie.
    other = client.post(
        f"{AUTH}/login",
        json={"email": ada.email, "password": PASSWORD},
        headers={"User-Agent": "Second browser"},
    )
    assert other.status_code == 200
    sessions = client.get(f"{AUTH}/sessions", headers=ada.bearer).json()
    assert len(sessions) == 2
    current = [s for s in sessions if s["current"]]
    assert [s["user_agent"] for s in current] == ["Second browser"]

    first = next(s for s in sessions if not s["current"])
    assert client.delete(f"{AUTH}/sessions/{first['id']}", headers=ada.bearer).status_code == 204
    assert client.delete(f"{AUTH}/sessions/{first['id']}", headers=ada.bearer).status_code == 404
    assert len(client.get(f"{AUTH}/sessions", headers=ada.bearer).json()) == 1

    client.post(f"{AUTH}/login", json={"email": ada.email, "password": PASSWORD})
    assert len(client.get(f"{AUTH}/sessions", headers=ada.bearer).json()) == 2
    ended = client.post(f"{AUTH}/sessions/end-others", headers=ada.bearer)
    assert ended.status_code == 200
    left = client.get(f"{AUTH}/sessions", headers=ada.bearer).json()
    assert [s["current"] for s in left] == [True]
    # The session that was kept still refreshes.
    assert client.post(f"{AUTH}/refresh").status_code == 200

    # Nobody can end another person's session.
    eve = register(client, "eve@example.com", "Rival Ltd")
    assert client.delete(f"{AUTH}/sessions/{left[0]['id']}", headers=eve.bearer).status_code == 404


def test_sign_in_history_shows_tries_and_changes(client: TestClient) -> None:
    ada = register(client, "ada@example.com")
    client.post(f"{AUTH}/login", json={"email": ada.email, "password": "wrong password"})
    client.post(f"{AUTH}/login", json={"email": ada.email, "password": PASSWORD})
    history = client.get(f"{AUTH}/login-history", headers=ada.bearer).json()
    assert [row["action"] for row in history] == [
        "auth.login",
        "auth.login_failed",
        "auth.registered",
    ]
    eve = register(client, "eve@example.com", "Rival Ltd")
    theirs = client.get(f"{AUTH}/login-history", headers=eve.bearer).json()
    assert [row["action"] for row in theirs] == ["auth.registered"]
