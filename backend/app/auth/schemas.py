from datetime import datetime
from typing import Annotated, Self

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    model_validator,
)

from app.tenancy.models import Role
from app.tenancy.schemas import CurrencyCode, OrganisationOut

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]
# Length limits only: long passphrases are encouraged, so no character-class rules.
NewPassword = Annotated[str, Field(min_length=10, max_length=128)]


class RegisterIn(BaseModel):
    email: EmailStr
    password: NewPassword
    full_name: Name
    # Needed unless the account is created from an invitation to an existing organisation.
    organisation_name: Name | None = None
    base_currency: CurrencyCode = "USD"
    # The token of an invitation link: the account joins that organisation instead.
    invitation_token: Annotated[str, Field(min_length=1, max_length=200)] | None = None

    @model_validator(mode="after")
    def _organisation_or_invitation(self) -> Self:
        if self.invitation_token is None and self.organisation_name is None:
            raise ValueError("Enter a name for your organisation")
        return self


Password = Annotated[str, Field(min_length=1, max_length=128)]
# A code from an authenticator app, or a recovery code.
TwoFactorCode = Annotated[str, Field(min_length=6, max_length=20)]


class LoginIn(BaseModel):
    email: EmailStr
    password: Password
    # Needed only for an account with two-factor sign-in.
    code: TwoFactorCode | None = None


class PasswordIn(BaseModel):
    password: Password


class TwoFactorCodeIn(BaseModel):
    code: TwoFactorCode


class TwoFactorStatusOut(BaseModel):
    enabled: bool
    recovery_codes_left: int


class TwoFactorSetupOut(BaseModel):
    # Shown once, for the authenticator app: as a QR code and to type in.
    secret: str
    otpauth_uri: str


class RecoveryCodesOut(BaseModel):
    # Shown once. Each works one time, in place of a code from the app.
    recovery_codes: list[str]


class SessionOut(BaseModel):
    id: str
    started_at: datetime
    last_used_at: datetime
    ip_address: str | None
    user_agent: str | None
    # The session this request came from.
    current: bool


class LoginEventOut(BaseModel):
    action: str
    at: datetime
    ip_address: str | None
    user_agent: str | None


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    email_verified: bool
    two_factor_enabled: bool = False
    is_platform_admin: bool = False


class EmailIn(BaseModel):
    email: EmailStr


class TokenIn(BaseModel):
    token: Annotated[str, Field(min_length=1, max_length=200)]


class PasswordResetIn(TokenIn):
    password: NewPassword


class MessageOut(BaseModel):
    detail: str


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
