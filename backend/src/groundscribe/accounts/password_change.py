"""Changing one's own password."""

from __future__ import annotations

from groundscribe.accounts.context import AccountRuntime
from groundscribe.accounts.directory import UserDirectory
from groundscribe.accounts.errors import WrongPassword
from groundscribe.accounts.passwords import check_password
from groundscribe.accounts.sessions import Identity, SessionStore
from groundscribe.accounts.throttle import SignInThrottle
from groundscribe.observability.logging import Correlation, event_logger

_log = event_logger(__name__)


def change_password(
    runtime: AccountRuntime,
    identity: Identity,
    *,
    current_password: str,
    new_password: str,
    client_address: str,
) -> None:
    """Replace the password and sign out every other browser.

    The session making the change is kept. The others are ended because a
    person changes a password when they suspect somebody else has it.

    A wrong current password counts against the account exactly as a failed
    sign-in does, and is paused with it. Otherwise a stolen session would be a
    way to guess the password without limit.
    """
    user, clock = identity.user, runtime.clock
    with runtime.transaction() as session:
        attempt = SignInThrottle(session, clock=clock, secrets=runtime.secrets).admit(
            user.login, client_address, field="current_password"
        )
    if not runtime.passwords.verify(user.password_hash, current_password):
        _log.warning("account.password_change_refused", Correlation(user_id=user.id))
        raise WrongPassword()
    check_password(new_password, login=user.login, field="new_password")
    password_hash = runtime.passwords.hash(new_password)

    with runtime.transaction() as session:
        SignInThrottle(session, clock=clock, secrets=runtime.secrets).succeeded(attempt)
        directory = UserDirectory(session, clock=clock)
        directory.set_password(directory.get(user.id), password_hash)
        SessionStore(session, settings=runtime.account_settings, clock=clock).revoke_all(
            user.id, keep=identity.session_id
        )
    _log.info("account.password_changed", Correlation(user_id=user.id))


__all__ = ["change_password"]
