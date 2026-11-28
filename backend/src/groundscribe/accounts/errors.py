"""Why an account request was refused.

Each message is written for the person at the screen: the API returns it as the
response's ``detail``. A refusal that is about one thing the person entered
names it as ``field``, in the request's own spelling, so the form can put the
message beside it.
"""

from __future__ import annotations

from datetime import timedelta


class AccountError(Exception):
    """Base of every refusal raised by the accounts package."""

    def __init__(self, message: str, *, field: str | None = None) -> None:
        super().__init__(message)
        #: The input the refusal is about, if it is about one.
        self.field = field


class NotFound(AccountError):
    """The row does not exist, or belongs to somebody else.

    One error for both, so an identifier cannot be probed for existence.
    """


class InvalidCredentials(AccountError):
    """The sign-in failed. Deliberately says nothing about why."""

    def __init__(self) -> None:
        super().__init__("The sign-in name or password is not correct.")


class AccountDisabled(AccountError):
    """The password was right, and the account is disabled."""

    def __init__(self) -> None:
        super().__init__("This account is disabled. Ask an administrator to enable it.")


class TooManyAttempts(AccountError):
    """Something is paused; ``retry_after`` says for how long. Password checks, by default."""

    def __init__(
        self,
        retry_after: timedelta,
        *,
        field: str | None = None,
        message: str = "Too many failed sign-in attempts. Wait a while, then try again.",
    ) -> None:
        super().__init__(message, field=field)
        self.retry_after = retry_after


class InvalidInput(AccountError):
    """A name or password does not meet the rules."""


class WrongPassword(AccountError):
    """The current password given to change a password was not correct."""

    def __init__(self) -> None:
        super().__init__("The current password is not correct.", field="current_password")


class Conflict(AccountError):
    """The request is well-formed and cannot be applied to the accounts as they are."""


class AdministratorRequired(AccountError):
    """The signed-in user is not an administrator."""

    def __init__(self) -> None:
        super().__init__("Only an administrator can manage accounts.")


__all__ = [
    "AccountDisabled",
    "AccountError",
    "AdministratorRequired",
    "Conflict",
    "InvalidCredentials",
    "InvalidInput",
    "NotFound",
    "TooManyAttempts",
    "WrongPassword",
]
