"""Encrypting small secrets that have to be stored, such as an API key a company enters.

The key is derived from `SECRET_KEY`, so a copy of the database alone does not give the
secrets away. Changing `SECRET_KEY` makes what was stored unreadable: it has to be entered
again.
"""

import base64

from cryptography.fernet import Fernet, InvalidToken
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

from app.core.config import get_settings


def _fernet(purpose: str) -> Fernet:
    key = HKDF(
        algorithm=hashes.SHA256(), length=32, salt=None, info=f"ledgernest {purpose}".encode()
    ).derive(get_settings().secret_key.get_secret_value().encode())
    return Fernet(base64.urlsafe_b64encode(key))


def encrypt(secret: str, purpose: str) -> str:
    return _fernet(purpose).encrypt(secret.encode()).decode()


def decrypt(stored: str, purpose: str) -> str | None:
    """The secret, or None when it cannot be read any more."""
    try:
        return _fernet(purpose).decrypt(stored.encode()).decode()
    except InvalidToken:
        return None
