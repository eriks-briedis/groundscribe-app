"""Random tokens, and the only form in which they are stored.

A token is 256 bits from the operating system. Because it is random rather than
chosen by a person, a plain SHA-256 is enough to store it: there is nothing to
guess faster than the hash's own output space.
"""

from __future__ import annotations

import hashlib
import secrets
import uuid

_TOKEN_BYTES = 32


def new_token() -> str:
    """A fresh URL-safe token. The caller hands it out once and keeps the hash."""
    return secrets.token_urlsafe(_TOKEN_BYTES)


def hash_token(token: str) -> str:
    """What is stored and looked up in place of the token itself."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_id() -> str:
    """A row identifier. Not a secret."""
    return uuid.uuid4().hex


__all__ = ["hash_token", "new_id", "new_token"]
