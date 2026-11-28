"""First-run setup: the one moment an account can be created without signing in.

While the users table is empty, anyone who can reach the application may create
its administrator. The moment a user exists, that door is closed for good.
There is no default account and no default password.
"""

from __future__ import annotations

from groundscribe.accounts.context import AccountRuntime
from groundscribe.accounts.directory import UserDirectory, clean_display_name, normalise_login
from groundscribe.accounts.enums import Role
from groundscribe.accounts.errors import Conflict
from groundscribe.accounts.passwords import check_password
from groundscribe.accounts.sessions import OpenedSession, SessionStore
from groundscribe.db import serialise
from groundscribe.observability.logging import Correlation, event_logger

SETUP_CLOSED = "Setup is already complete. Sign in instead."

_LOCK = "first-run"

_log = event_logger(__name__)


def setup_required(runtime: AccountRuntime) -> bool:
    """Whether the installation still has no users."""
    with runtime.read_transaction() as session:
        return UserDirectory(session, clock=runtime.clock).is_empty()


def create_first_administrator(
    runtime: AccountRuntime, *, display_name: str, login: str, password: str, user_agent: str
) -> OpenedSession:
    """Create the administrator and sign them in.

    Emptiness is checked twice: once before the password is hashed, so a closed
    door costs a caller nothing to knock on, and again in the transaction that
    writes. That second check is made one request at a time, or two requests
    arriving together would each find no users and each create one.
    """
    if not setup_required(runtime):
        raise Conflict(SETUP_CLOSED)
    login = normalise_login(login)
    display_name = clean_display_name(display_name)
    check_password(password, login=login)
    password_hash = runtime.passwords.hash(password)

    with runtime.transaction() as session:
        serialise(session, _LOCK)
        directory = UserDirectory(session, clock=runtime.clock)
        if not directory.is_empty():
            raise Conflict(SETUP_CLOSED)
        user = directory.create(
            display_name=display_name,
            login=login,
            role=Role.ADMINISTRATOR,
            password_hash=password_hash,
        )
        opened = SessionStore(session, settings=runtime.account_settings, clock=runtime.clock).open(
            user, user_agent=user_agent
        )
    _log.info("account.created", Correlation(user_id=user.id), role=user.role.value, first_run=True)
    return opened


__all__ = ["SETUP_CLOSED", "create_first_administrator", "setup_required"]
