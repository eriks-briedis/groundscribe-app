"""Slowing down password guessing.

Two limits over the same table of attempts, both within a fifteen-minute
window:

- five failures for one sign-in name pause that name, whether or not it belongs
  to an account;
- twenty failures from one client address pause that address, which bounds
  guessing spread across many names.

A pause lasts fifteen minutes from the failure that caused it and ends by
itself. Attempts refused during a pause are not recorded, so repeating them
cannot extend it. A success clears the count for its own sign-in name only.

**An attempt is counted before its password is checked.** :meth:`admit`
decides and records in one step, under a lock, and the attempt stands as a
failure until :meth:`succeeded` says otherwise. Counted afterwards, any number
of guesses sent at the same moment would each see a count below the limit.

The same count covers every place a password is checked against an account:
signing in, and giving the current password to change it.
"""

from __future__ import annotations

from datetime import datetime, timedelta

from sqlalchemy import ColumnElement, delete, func, select
from sqlalchemy.orm import Session

from groundscribe.accounts.context import Clock
from groundscribe.accounts.errors import TooManyAttempts
from groundscribe.accounts.models import SignInAttempt
from groundscribe.accounts.tokens import new_id
from groundscribe.db import serialise

LOGIN_FAILURE_LIMIT = 5
ADDRESS_FAILURE_LIMIT = 20
WINDOW = timedelta(minutes=15)

#: Attempts older than this are deleted whenever a new one is recorded.
RETENTION = timedelta(days=1)

#: How much of a typed sign-in name is kept. Longer than any valid one.
MAX_RECORDED_LOGIN_LENGTH = 64

_LOCK = "sign-in-attempts"


class SignInThrottle:
    """The sign_in_attempts table. Bound to a session and never commits."""

    def __init__(self, session: Session, *, clock: Clock) -> None:
        self._session = session
        self._clock = clock

    def retry_after(self, login: str, client_address: str) -> timedelta | None:
        """How long sign-in is paused for this name or address; ``None`` if it is not."""
        now = self._clock()
        window_start = now - WINDOW
        last_success = self._session.scalar(
            select(func.max(SignInAttempt.attempted_at)).where(
                SignInAttempt.login == _recorded(login),
                SignInAttempt.succeeded.is_(True),
                SignInAttempt.attempted_at > window_start,
            )
        )
        pauses = (
            self._pause(
                SignInAttempt.login == _recorded(login),
                limit=LOGIN_FAILURE_LIMIT,
                since=last_success or window_start,
                now=now,
            ),
            self._pause(
                SignInAttempt.client_address == client_address,
                limit=ADDRESS_FAILURE_LIMIT,
                since=window_start,
                now=now,
            ),
        )
        return max((pause for pause in pauses if pause is not None), default=None)

    def admit(self, login: str, client_address: str, *, field: str | None = None) -> str:
        """Count one attempt, or refuse it because the name or address is paused.

        Returns the attempt's id, for :meth:`succeeded`. The caller's
        transaction must end before the password is checked: the lock taken
        here is held until it does.
        """
        serialise(self._session, _LOCK)
        pause = self.retry_after(login, client_address)
        if pause is not None:
            raise TooManyAttempts(pause, field=field)
        now = self._clock()
        self._session.execute(
            delete(SignInAttempt).where(SignInAttempt.attempted_at < now - RETENTION)
        )
        attempt = SignInAttempt(
            id=new_id(),
            login=_recorded(login),
            client_address=client_address,
            succeeded=False,
            attempted_at=now,
        )
        self._session.add(attempt)
        self._session.flush()
        return attempt.id

    def succeeded(self, attempt_id: str) -> None:
        """Record that the attempt's password was right."""
        self._session.get_one(SignInAttempt, attempt_id).succeeded = True

    def _pause(
        self, scope: ColumnElement[bool], *, limit: int, since: datetime, now: datetime
    ) -> timedelta | None:
        failures, newest = self._session.execute(
            select(func.count(), func.max(SignInAttempt.attempted_at)).where(
                scope,
                SignInAttempt.succeeded.is_(False),
                SignInAttempt.attempted_at > since,
            )
        ).one()
        if failures < limit:
            return None
        pause: timedelta = newest + WINDOW - now
        return pause


def _recorded(login: str) -> str:
    return login[:MAX_RECORDED_LOGIN_LENGTH]


__all__ = [
    "ADDRESS_FAILURE_LIMIT",
    "LOGIN_FAILURE_LIMIT",
    "MAX_RECORDED_LOGIN_LENGTH",
    "RETENTION",
    "WINDOW",
    "SignInThrottle",
]
