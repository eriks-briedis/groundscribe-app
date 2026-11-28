"""How long sessions and one-time links last on this installation."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import timedelta

SESSION_IDLE_DAYS_ENV = "GROUNDSCRIBE_SESSION_IDLE_DAYS"
SESSION_MAX_DAYS_ENV = "GROUNDSCRIBE_SESSION_MAX_DAYS"
SETUP_TOKEN_HOURS_ENV = "GROUNDSCRIBE_SETUP_TOKEN_HOURS"

DEFAULT_SESSION_IDLE_DAYS = 14
DEFAULT_SESSION_MAX_DAYS = 90
DEFAULT_SETUP_TOKEN_HOURS = 72


@dataclass(frozen=True)
class AccountSettings:
    """The lifetimes an operator may change.

    ``session_idle`` ends a session nobody has used for that long;
    ``session_max`` ends it regardless of use.
    """

    session_idle: timedelta = timedelta(days=DEFAULT_SESSION_IDLE_DAYS)
    session_max: timedelta = timedelta(days=DEFAULT_SESSION_MAX_DAYS)
    setup_token_lifetime: timedelta = timedelta(hours=DEFAULT_SETUP_TOKEN_HOURS)

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> AccountSettings:
        source = os.environ if environ is None else environ
        return cls(
            session_idle=timedelta(
                days=_positive(source, SESSION_IDLE_DAYS_ENV, DEFAULT_SESSION_IDLE_DAYS)
            ),
            session_max=timedelta(
                days=_positive(source, SESSION_MAX_DAYS_ENV, DEFAULT_SESSION_MAX_DAYS)
            ),
            setup_token_lifetime=timedelta(
                hours=_positive(source, SETUP_TOKEN_HOURS_ENV, DEFAULT_SETUP_TOKEN_HOURS)
            ),
        )


def _positive(environ: Mapping[str, str], name: str, default: int) -> int:
    """A whole number above zero, or a refusal to start.

    A lifetime that silently fell back to its default would leave an operator
    believing sessions end sooner than they do.
    """
    raw = environ.get(name, "").strip()
    if not raw:
        return default
    if not raw.isdecimal() or int(raw) < 1:
        raise ValueError(f"{name} must be a whole number of at least 1, not {raw!r}")
    return int(raw)


__all__ = [
    "DEFAULT_SESSION_IDLE_DAYS",
    "DEFAULT_SESSION_MAX_DAYS",
    "DEFAULT_SETUP_TOKEN_HOURS",
    "SESSION_IDLE_DAYS_ENV",
    "SESSION_MAX_DAYS_ENV",
    "SETUP_TOKEN_HOURS_ENV",
    "AccountSettings",
]
