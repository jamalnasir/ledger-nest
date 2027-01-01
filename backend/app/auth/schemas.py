from typing import Annotated

from pydantic import BaseModel, ConfigDict, EmailStr, Field, StringConstraints

from app.tenancy.models import Role
from app.tenancy.schemas import CurrencyCode, OrganisationOut

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
# Length limits only: long passphrases are encouraged, so no character-class rules.
NewPassword = Annotated[str, Field(min_length=10, max_length=128)]


class RegisterIn(BaseModel):
    email: EmailStr
    password: NewPassword
    full_name: Name
    organisation_name: Name
    base_currency: CurrencyCode = "USD"


class LoginIn(BaseModel):
    email: EmailStr
    password: Annotated[str, Field(min_length=1, max_length=128)]


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"  # noqa: S105
    expires_in: int
    user: UserOut


class DemoAccountOut(BaseModel):
    role: Role
    full_name: str
    email: str
    password: str


class MeOut(BaseModel):
    user: UserOut
    organisations: list[OrganisationOut]
