"""Using a one-time link to set a password.

Using a link ends every session the account had: whoever knew the old password,
or held a browser signed in with it, is signed out.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from groundscribe.accounts.context import AccountRuntime
from groundscribe.accounts.directory import UserDirectory
from groundscribe.accounts.enums import TokenPurpose
from groundscribe.accounts.models import User
from groundscribe.accounts.passwords import check_password
from groundscribe.accounts.sessions import OpenedSession, SessionStore
from groundscribe.accounts.setup_tokens import SetupTokens
from groundscribe.observability.logging import Correlation, event_logger

_log = event_logger(__name__)


def describe_link(runtime: AccountRuntime, token: str) -> tuple[User, TokenPurpose]:
    """Whose link ``token`` is and what it is for, if it can still be used."""
    with runtime.read_transaction() as session:
        row, user = _tokens(runtime, session).find(token)
        return user, row.purpose


def redeem_link(
    runtime: AccountRuntime, token: str, *, password: str, user_agent: str
) -> OpenedSession:
    """Set the password, spend the link, end the account's sessions, open a new one.

    The link is looked up before the password is hashed, so a dead link is
    refused cheaply, and again in the transaction that writes, so it cannot be
    spent twice.
    """
    settings, clock = runtime.account_settings, runtime.clock
    user, purpose = describe_link(runtime, token)
    check_password(password, login=user.login)
    password_hash = runtime.passwords.hash(password)

    with runtime.transaction() as session:
        tokens = _tokens(runtime, session)
        row, user = tokens.find(token)
        # Spent first: the request that loses a race for the link changes nothing.
        tokens.mark_used(row)
        UserDirectory(session, clock=clock).set_password(user, password_hash)
        sessions = SessionStore(session, settings=settings, clock=clock)
        sessions.revoke_all(user.id)
        opened = sessions.open(user, user_agent=user_agent)
    _log.info("account.password_set", Correlation(user_id=user.id), purpose=purpose.value)
    return opened


def _tokens(runtime: AccountRuntime, session: Session) -> SetupTokens:
    return SetupTokens(session, settings=runtime.account_settings, clock=runtime.clock)


__all__ = ["describe_link", "redeem_link"]
