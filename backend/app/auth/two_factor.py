"""Two-factor sign-in with an authenticator app (time-based one-time codes, RFC 6238).

The shared secret is stored encrypted with a key derived from `SECRET_KEY`, so a copy of
the database alone does not let anyone make codes. Recovery codes are stored as hashes.
"""

import base64
import hashlib
import hmac
import secrets
import struct
import time
from urllib.parse import quote, urlencode

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.auth.models import User
from app.core.config import get_settings

ISSUER = "LedgerNest"
STEP_SECONDS = 30
DIGITS = 6
RECOVERY_CODES = 10


def _fernet() -> Fernet:
    key = HKDF(
        algorithm=hashes.SHA256(), length=32, salt=None, info=b"ledgernest two-factor secrets"
    ).derive(get_settings().secret_key.get_secret_value().encode())
    return Fernet(base64.urlsafe_b64encode(key))


def new_secret() -> str:
    """A fresh shared secret, in the base32 form authenticator apps take."""
    return base64.b32encode(secrets.token_bytes(20)).decode()


def encrypt_secret(secret: str) -> str:
    return _fernet().encrypt(secret.encode()).decode()


def decrypt_secret(stored: str) -> str | None:
    try:
        return _fernet().decrypt(stored.encode()).decode()
    except InvalidToken:  # SECRET_KEY was changed since the secret was stored
        return None


def otpauth_uri(secret: str, email: str) -> str:
    """What the QR code holds: the secret, and the names the app shows for it."""
    label = quote(f"{ISSUER}:{email}")
    return f"otpauth://totp/{label}?" + urlencode({"secret": secret, "issuer": ISSUER})


def code_at(secret: str, step: int) -> str:
    digest = hmac.new(base64.b32decode(secret), struct.pack(">Q", step), hashlib.sha1).digest()
    offset = digest[-1] & 0x0F
    number = struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF
    return str(number % 10**DIGITS).zfill(DIGITS)


def current_step(now: float | None = None) -> int:
    return int((time.time() if now is None else now) // STEP_SECONDS)


def matching_step(secret: str, code: str, now: float | None = None) -> int | None:
    """The time step `code` belongs to: this one, or one either side to allow for clocks
    that are a little off. None if the code is wrong.
    """
    digits = code.replace(" ", "")
    if len(digits) != DIGITS or not digits.isdigit():
        return None
    step = current_step(now)
    for candidate in (step, step - 1, step + 1):
        if hmac.compare_digest(code_at(secret, candidate), digits):
            return candidate
    return None


def _hash_recovery(code: str) -> str:
    return hashlib.sha256(code.replace("-", "").replace(" ", "").lower().encode()).hexdigest()


def new_recovery_codes() -> tuple[list[str], list[str]]:
    """Ten single-use codes for when the phone is lost: as shown once, and as stored."""
    codes = [f"{secrets.token_hex(3)}-{secrets.token_hex(3)}" for _ in range(RECOVERY_CODES)]
    return codes, [_hash_recovery(code) for code in codes]


def check_code(user: User, code: str) -> bool:
    """Checks a code at sign-in and uses it up: an authenticator code works once, and so
    does a recovery code. Changes `user`; the caller commits.
    """
    if user.totp_secret is None or user.totp_enabled_at is None:
        return False
    secret = decrypt_secret(user.totp_secret)
    if secret is not None:
        step = matching_step(secret, code)
        if step is not None:
            # A code that was already used, or an older one, is refused.
            if user.totp_last_step is not None and step <= user.totp_last_step:
                return False
            user.totp_last_step = step
            return True
    hashed = _hash_recovery(code)
    stored = list(user.recovery_codes or [])
    for candidate in stored:
        if hmac.compare_digest(candidate, hashed):
            stored.remove(candidate)
            user.recovery_codes = stored
            return True
    return False
