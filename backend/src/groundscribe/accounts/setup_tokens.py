"""One-time links for setting a password.

The server sends no email. A token is handed once to whoever asked for it (an
administrator, or someone at the server's command line) and they pass the link
on. Only its hash is stored.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, cast

from sqlalchemy import CursorResult, select, update
from sqlalchemy.orm import Session

from groundscribe.accounts.context import Clock
from groundscribe.accounts.enums import TokenPurpose
from groundscribe.accounts.errors import NotFound
from groundscribe.accounts.models import SetupToken, User
from groundscribe.accounts.settings import AccountSettings
from groundscribe.accounts.tokens import hash_token, new_id, new_token

DEAD_LINK = "This link is not valid. It may have been used already, or expired."


@dataclass(frozen=True)
class IssuedToken:
    """A link token at the only moment it exists in the clear."""

    token: str
    purpose: TokenPurpose
    expires_at: datetime


class SetupTokens:
    """The setup_tokens table. Bound to a session and never commits."""

    def __init__(self, session: Session, *, settings: AccountSettings, clock: Clock) -> None:
        self._session = session
        self._settings = settings
        self._clock = clock

    def issue(self, user: User) -> IssuedToken:
        """A new link for ``user``; any earlier unused one stops working now."""
        now = self._clock()
        self.expire_outstanding(user)
        token = new_token()
        row = SetupToken(
            id=new_id(),
            user_id=user.id,
            token_hash=hash_token(token),
            purpose=TokenPurpose.SETUP if user.password_hash is None else TokenPurpose.RESET,
            created_at=now,
            expires_at=now + self._settings.setup_token_lifetime,
        )
        self._session.add(row)
        self._session.flush()
        return IssuedToken(token=token, purpose=row.purpose, expires_at=row.expires_at)

    def find(self, token: str) -> tuple[SetupToken, User]:
        """The usable link ``token`` names, with its user.

        Unknown, used, expired, and belonging to a disabled account are all the
        same refusal: the holder of a dead link learns nothing from it.
        """
        found = self._session.execute(
            select(SetupToken, User)
            .join(User, User.id == SetupToken.user_id)
            .where(
                SetupToken.token_hash == hash_token(token),
                SetupToken.used_at.is_(None),
                SetupToken.expires_at > self._clock(),
                User.disabled_at.is_(None),
            )
        ).first()
        if found is None:
            raise NotFound(DEAD_LINK)
        return found[0], found[1]

    def expire_outstanding(self, user: User) -> None:
        """End every link of ``user`` that could still be used."""
        now = self._clock()
        self._session.execute(
            update(SetupToken)
            .where(
                SetupToken.user_id == user.id,
                SetupToken.used_at.is_(None),
                SetupToken.expires_at > now,
            )
            .values(expires_at=now)
        )

    def mark_used(self, row: SetupToken) -> None:
        """Spend the link, or refuse because another request spent it first.

        One conditional update rather than a read and a write: of two requests
        holding the same link, the database lets exactly one change the row.
        """
        spent = cast(
            "CursorResult[Any]",
            self._session.execute(
                update(SetupToken)
                .where(SetupToken.id == row.id, SetupToken.used_at.is_(None))
                .values(used_at=self._clock())
            ),
        )
        if spent.rowcount != 1:
            raise NotFound(DEAD_LINK)


__all__ = ["IssuedToken", "SetupTokens"]
