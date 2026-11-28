"""Managing other people's accounts: create, disable, enable, reset.

Used by the administrator routes and by the command line. Nothing here reads
or returns anything a user has written; it changes who may sign in.
"""

from __future__ import annotations

from sqlalchemy.orm import Session

from groundscribe.accounts.context import Clock
from groundscribe.accounts.directory import UserDirectory
from groundscribe.accounts.enums import Role
from groundscribe.accounts.errors import Conflict
from groundscribe.accounts.models import User
from groundscribe.accounts.sessions import SessionStore
from groundscribe.accounts.settings import AccountSettings
from groundscribe.accounts.setup_tokens import IssuedToken, SetupTokens
from groundscribe.observability.logging import Correlation, event_logger

#: Recorded as the actor when a change is made from the server's shell.
COMMAND_LINE = "command-line"

_log = event_logger(__name__)


class AccountManager:
    """Account changes with their consequences. Bound to a session; never commits."""

    def __init__(self, session: Session, *, settings: AccountSettings, clock: Clock) -> None:
        self._directory = UserDirectory(session, clock=clock)
        self._sessions = SessionStore(session, settings=settings, clock=clock)
        self._tokens = SetupTokens(session, settings=settings, clock=clock)

    def create(
        self, *, display_name: str, login: str, role: Role, actor: User
    ) -> tuple[User, IssuedToken]:
        """A new account with no password, and the link that lets its owner set one."""
        user = self._directory.create(display_name=display_name, login=login, role=role)
        issued = self._tokens.issue(user)
        _log.info("account.created", _about(user), role=role.value, actor_id=actor.id)
        return user, issued

    def disable(self, user: User, *, actor: User) -> None:
        """Stop ``user`` signing in and end their sessions at once. Deletes nothing."""
        self._directory.disable(user, actor=actor)
        self._sessions.revoke_all(user.id)
        # Or a link issued before would work again the moment the account is enabled.
        self._tokens.expire_outstanding(user)
        _log.info("account.disabled", _about(user), actor_id=actor.id)

    def enable(self, user: User, *, actor: User) -> None:
        self._directory.enable(user)
        _log.info("account.enabled", _about(user), actor_id=actor.id)

    def reset(self, user: User, *, actor_id: str) -> IssuedToken:
        """A new link for ``user``, ending their sessions.

        The existing password keeps working until the link is used, so a reset
        issued by mistake locks nobody out.

        Not for one's own account: the reset would end the session it was made
        from, and a signed-in person changes their password directly.
        """
        if user.id == actor_id:
            raise Conflict(
                "You cannot reset your own account. Change your password in Settings instead."
            )
        if user.disabled_at is not None:
            raise Conflict("This account is disabled. Enable it before resetting its password.")
        self._sessions.revoke_all(user.id)
        issued = self._tokens.issue(user)
        _log.info("account.reset_issued", _about(user), actor_id=actor_id)
        return issued


def _about(user: User) -> Correlation:
    return Correlation(user_id=user.id)


__all__ = ["COMMAND_LINE", "AccountManager"]
