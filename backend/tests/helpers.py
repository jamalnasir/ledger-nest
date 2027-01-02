from dataclasses import dataclass

from fastapi.testclient import TestClient

PASSWORD = "a long test passphrase"


@dataclass(frozen=True)
class Account:
    """A registered user and the organisation created with them."""

    email: str
    token: str
    organisation_id: int
    # None: the organisation's first company.
    company_id: int | None = None

    @property
    def headers(self) -> dict[str, str]:
        headers = {
            "Authorization": f"Bearer {self.token}",
            "X-Organisation-Id": str(self.organisation_id),
        }
        if self.company_id is not None:
            headers["X-Company-Id"] = str(self.company_id)
        return headers

    def in_company(self, company_id: int) -> "Account":
        """The same user working in another company of the organisation."""
        return Account(self.email, self.token, self.organisation_id, company_id)

    @property
    def bearer(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.token}"}


def register(client: TestClient, email: str, organisation: str = "Acme Ltd") -> Account:
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": email,
            "password": PASSWORD,
            "full_name": email.split("@")[0].title(),
            "organisation_name": organisation,
        },
    )
    assert response.status_code == 201, response.text
    token = response.json()["access_token"]
    me = client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {token}"}).json()
    return Account(email=email, token=token, organisation_id=me["organisations"][0]["id"])
