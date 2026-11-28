"""Signing in with a name and a password.

The flow owns its transactions, for two reasons. A failed attempt must be
recorded even though the request is refused, and the password check, which is
slow on purpose, must not run while a database lock is held.

Every failure looks the same from outside: an unknown name, a wrong password,
an account that has no password yet and a disabled account all take one
password verification and return one message. The exception is a disabled
account given its *correct* password, which is told that it is disabled.
"""

from __future__ import annotations

from groundscribe.accounts.context import AccountRuntime
from groundscribe.accounts.directory import UserDirectory
from groundscribe.accounts.errors import AccountDisabled, InvalidCredentials, TooManyAttempts
from groundscribe.accounts.models import User
from groundscribe.accounts.sessions import OpenedSession, SessionStore
from groundscribe.accounts.throttle import SignInThrottle
from groundscribe.observability.logging import Correlation, event_logger

_log = event_logger(__name__)


def sign_in(
    runtime: AccountRuntime, *, login: str, password: str, client_address: str, user_agent: str
) -> OpenedSession:
    """Open a session for ``login``, or refuse without saying which part was wrong."""
    login = login.strip().lower()
    clock = runtime.clock
    with runtime.read_transaction() as session:
        pause = SignInThrottle(session, clock=clock).retry_after(login, client_address)
        user = None if pause is not None else UserDirectory(session, clock=clock).by_login(login)
    if pause is not None:
        _log.warning("sign_in.locked", client_address=client_address)
        raise TooManyAttempts(pause)

    stored = user.password_hash if user is not None else None
    matches = runtime.passwords.verify(stored, password)
    if user is None or stored is None or not matches or user.disabled_at is not None:
        with runtime.transaction() as session:
            SignInThrottle(session, clock=clock).record(login, client_address, succeeded=False)
        # The typed name is left out: people type passwords into the wrong field.
        _log.warning("sign_in.failed", _correlation(user), client_address=client_address)
        raise AccountDisabled() if user is not None and matches else InvalidCredentials()

    passwords = runtime.passwords
    replacement = passwords.hash(password) if passwords.needs_rehash(stored) else None
    with runtime.transaction() as session:
        SignInThrottle(session, clock=clock).record(login, client_address, succeeded=True)
        current = session.get_one(User, user.id)
        if replacement is not None:
            current.password_hash = replacement
        opened = SessionStore(session, settings=runtime.account_settings, clock=clock).open(
            current, user_agent=user_agent
        )
    _log.info("sign_in.succeeded", _correlation(user), client_address=client_address)
    return opened


def _correlation(user: User | None) -> Correlation | None:
    return Correlation(user_id=user.id) if user is not None else None


__all__ = ["sign_in"]
