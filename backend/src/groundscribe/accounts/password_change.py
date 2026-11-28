"""Changing one's own password."""

from __future__ import annotations

from groundscribe.accounts.context import AccountRuntime
from groundscribe.accounts.directory import UserDirectory
from groundscribe.accounts.errors import WrongPassword
from groundscribe.accounts.passwords import check_password
from groundscribe.accounts.sessions import Identity, SessionStore
from groundscribe.observability.logging import Correlation, event_logger

_log = event_logger(__name__)


def change_password(
    runtime: AccountRuntime, identity: Identity, *, current_password: str, new_password: str
) -> None:
    """Replace the password and sign out every other browser.

    The session making the change is kept. The others are ended because a
    person changes a password when they suspect somebody else has it.
    """
    user = identity.user
    if not runtime.passwords.verify(user.password_hash, current_password):
        raise WrongPassword()
    check_password(new_password, login=user.login)
    password_hash = runtime.passwords.hash(new_password)

    clock = runtime.clock
    with runtime.transaction() as session:
        directory = UserDirectory(session, clock=clock)
        directory.set_password(directory.get(user.id), password_hash)
        SessionStore(session, settings=runtime.account_settings, clock=clock).revoke_all(
            user.id, keep=identity.session_id
        )
    _log.info("account.password_changed", Correlation(user_id=user.id))


__all__ = ["change_password"]
