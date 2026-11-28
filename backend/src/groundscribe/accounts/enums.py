"""The account vocabulary.

Persisted verbatim, so renaming a member rewrites the meaning of rows already on
disk.
"""

from __future__ import annotations

from enum import StrEnum


class Role(StrEnum):
    """What an account may do beyond its own work.

    An administrator manages accounts. The role grants nothing over another
    user's content.
    """

    ADMINISTRATOR = "administrator"
    USER = "user"


class AccountStatus(StrEnum):
    """Whether an account can sign in, derived from its row rather than stored."""

    ACTIVE = "active"
    #: Created, but its setup link has not been used: there is no password yet.
    PENDING = "pending"
    DISABLED = "disabled"


class TokenPurpose(StrEnum):
    """Why a one-time link was issued."""

    SETUP = "setup"
    RESET = "reset"


__all__ = ["AccountStatus", "Role", "TokenPurpose"]
