"""What the account flows need from the application's runtime.

A protocol rather than an import of the runtime itself, which is assembled from
this package and so cannot be imported by it.
"""

from __future__ import annotations

from collections.abc import Callable
from contextlib import AbstractContextManager
from datetime import UTC, datetime
from typing import Protocol

from sqlalchemy.orm import Session

from groundscribe.accounts.passwords import Passwords
from groundscribe.accounts.settings import AccountSettings
from groundscribe.privacy.encryption import SecretBox

Clock = Callable[[], datetime]


def utc_now() -> datetime:
    return datetime.now(UTC)


class AccountRuntime(Protocol):
    """The parts of the runtime a flow that manages its own transactions uses."""

    @property
    def clock(self) -> Clock: ...

    @property
    def passwords(self) -> Passwords: ...

    @property
    def account_settings(self) -> AccountSettings: ...

    @property
    def secrets(self) -> SecretBox: ...

    def transaction(self) -> AbstractContextManager[Session]: ...

    def read_transaction(self) -> AbstractContextManager[Session]: ...


__all__ = ["AccountRuntime", "Clock", "utc_now"]
