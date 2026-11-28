"""Sessions: opening one, recognising it on the next request, and ending it.

The browser holds a random token; the table holds its hash. A session is live
while it is not revoked, its absolute end has not passed, it has been used
within the idle limit, and its user is not disabled. All four are checked on
every request, so ending a session takes effect on the very next one.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from sqlalchemy import ColumnElement, select
from sqlalchemy.orm import Session

from groundscribe.accounts.context import AccountRuntime, Clock
from groundscribe.accounts.models import User, UserSession
from groundscribe.accounts.settings import AccountSettings
from groundscribe.accounts.tokens import hash_token, new_id, new_token
from groundscribe.accounts.user_agent import MAX_USER_AGENT_LENGTH, session_label
from groundscribe.observability.logging import Correlation, event_logger

#: ``last_seen_at`` is written at most this often, so that reading a page is
#: not a database write per request.
TOUCH_INTERVAL = timedelta(minutes=1)

_log = event_logger(__name__)


@dataclass(frozen=True)
class Identity:
    """Who a request is from, and through which session."""

    user: User
    session_id: str


@dataclass(frozen=True)
class OpenedSession:
    """A session that was just opened: the only moment its token exists in the clear."""

    user: User
    token: str
    expires_at: datetime


class SessionStore:
    """The sessions table. Bound to a session and never commits."""

    def __init__(self, session: Session, *, settings: AccountSettings, clock: Clock) -> None:
        self._session = session
        self._settings = settings
        self._clock = clock

    def open(self, user: User, *, user_agent: str) -> OpenedSession:
        now = self._clock()
        token = new_token()
        row = UserSession(
            id=new_id(),
            user_id=user.id,
            token_hash=hash_token(token),
            created_at=now,
            last_seen_at=now,
            expires_at=now + self._settings.session_max,
            user_agent=user_agent[:MAX_USER_AGENT_LENGTH],
            label=session_label(user_agent),
        )
        self._session.add(row)
        self._session.flush()
        return OpenedSession(user=user, token=token, expires_at=row.expires_at)

    def find_live(self, token: str) -> tuple[UserSession, User] | None:
        """The live session ``token`` opens, with its user, if there is one."""
        found = self._session.execute(
            select(UserSession, User)
            .join(User, User.id == UserSession.user_id)
            .where(
                UserSession.token_hash == hash_token(token),
                User.disabled_at.is_(None),
                *self._live(),
            )
        ).first()
        return None if found is None else (found[0], found[1])

    def is_live(self, session_id: str) -> bool:
        """Whether the session with this id is still one a request would be let in with."""
        found = self._session.scalar(
            select(UserSession.id)
            .join(User, User.id == UserSession.user_id)
            .where(UserSession.id == session_id, User.disabled_at.is_(None), *self._live())
        )
        return found is not None

    def touch(self, session_id: str) -> None:
        self._session.get_one(UserSession, session_id).last_seen_at = self._clock()

    def live(self, user_id: str) -> list[UserSession]:
        return list(
            self._session.scalars(
                select(UserSession)
                .where(UserSession.user_id == user_id, *self._live())
                .order_by(UserSession.created_at.desc(), UserSession.id)
            )
        )

    def revoke(self, row: UserSession) -> None:
        if row.revoked_at is None:
            row.revoked_at = self._clock()
            _log.info("session.revoked", Correlation(user_id=row.user_id), sessions=1)

    def revoke_all(self, user_id: str, *, keep: str | None = None) -> int:
        """End every live session of ``user_id`` except ``keep``; how many ended."""
        now = self._clock()
        ended = [row for row in self.live(user_id) if row.id != keep]
        for row in ended:
            row.revoked_at = now
        if ended:
            _log.info("session.revoked", Correlation(user_id=user_id), sessions=len(ended))
        return len(ended)

    def _live(self) -> tuple[ColumnElement[bool], ...]:
        now = self._clock()
        return (
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
            UserSession.last_seen_at > now - self._settings.session_idle,
        )


def authenticate(runtime: AccountRuntime, token: str) -> Identity | None:
    """Who ``token`` signs in, or nobody.

    Read in a transaction that takes no write lock. The idle clock is advanced
    in a second, short one, and only when it is stale enough to be worth it.
    """
    settings, clock = runtime.account_settings, runtime.clock
    with runtime.read_transaction() as session:
        found = SessionStore(session, settings=settings, clock=clock).find_live(token)
    if found is None:
        return None
    row, user = found
    if clock() - row.last_seen_at >= TOUCH_INTERVAL:
        with runtime.transaction() as session:
            SessionStore(session, settings=settings, clock=clock).touch(row.id)
    return Identity(user=user, session_id=row.id)


def session_is_live(runtime: AccountRuntime, session_id: str) -> bool:
    """Whether a session opened earlier still stands: for work that outlives a request."""
    with runtime.read_transaction() as session:
        return SessionStore(
            session, settings=runtime.account_settings, clock=runtime.clock
        ).is_live(session_id)


__all__ = [
    "TOUCH_INTERVAL",
    "Identity",
    "OpenedSession",
    "SessionStore",
    "authenticate",
    "session_is_live",
]
