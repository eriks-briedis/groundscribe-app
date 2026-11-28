"""Password hashing and the password rules.

Hashing is argon2id through ``argon2-cffi`` with the library's recommended
parameters. Nothing here is original cryptography.
"""

from __future__ import annotations

import secrets

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError

from groundscribe.accounts.errors import InvalidInput

MIN_PASSWORD_LENGTH = 12
#: An upper bound so that hashing cost cannot be driven by the request body.
MAX_PASSWORD_LENGTH = 256


class Passwords:
    """Hashes and verifies passwords with one set of argon2 parameters."""

    def __init__(self, hasher: PasswordHasher | None = None) -> None:
        self._hasher = hasher or PasswordHasher()
        # Verified against when there is no real hash to check, so an unknown
        # sign-in name costs the same time as a wrong password.
        self._decoy = self._hasher.hash(secrets.token_urlsafe())

    def hash(self, password: str) -> str:
        return self._hasher.hash(password)

    def verify(self, stored: str | None, password: str) -> bool:
        """Whether ``password`` matches ``stored``.

        Always performs one verification. With nothing stored, or a password
        too long to be valid, the work is done against the decoy and the
        answer is no.
        """
        if stored is None or len(password) > MAX_PASSWORD_LENGTH:
            self._matches(self._decoy, password[:MAX_PASSWORD_LENGTH])
            return False
        return self._matches(stored, password)

    def needs_rehash(self, stored: str) -> bool:
        """Whether ``stored`` was made with parameters other than the current ones."""
        return self._hasher.check_needs_rehash(stored)

    def _matches(self, stored: str, password: str) -> bool:
        try:
            return self._hasher.verify(stored, password)
        except (VerificationError, InvalidHashError):
            return False


def check_password(password: str, *, login: str, field: str = "password") -> None:
    """Refuse a password that breaks the rules, naming the input it arrived in.

    Length is the only requirement, apart from not repeating the sign-in name.
    Composition rules are left out on purpose: they make passwords harder to
    remember without making them harder to guess.
    """
    if len(password) < MIN_PASSWORD_LENGTH:
        raise InvalidInput(
            f"The password must be at least {MIN_PASSWORD_LENGTH} characters long.", field=field
        )
    if len(password) > MAX_PASSWORD_LENGTH:
        raise InvalidInput(
            f"The password must be at most {MAX_PASSWORD_LENGTH} characters long.", field=field
        )
    if password.lower() == login.lower():
        raise InvalidInput("The password must not be the same as the sign-in name.", field=field)


__all__ = ["MAX_PASSWORD_LENGTH", "MIN_PASSWORD_LENGTH", "Passwords", "check_password"]
