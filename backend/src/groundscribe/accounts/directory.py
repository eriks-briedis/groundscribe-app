"""The users table, as the operations the rest of the package needs.

Bound to a session and never commits; whoever opened the transaction ends it.
"""

from __future__ import annotations

import re

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from groundscribe.accounts.context import Clock
from groundscribe.accounts.enums import AccountStatus, Role
from groundscribe.accounts.errors import Conflict, InvalidInput, NotFound
from groundscribe.accounts.models import User
from groundscribe.accounts.tokens import new_id

MAX_DISPLAY_NAME_LENGTH = 80

_LOGIN = re.compile(r"[a-z0-9._-]{3,32}")


def normalise_login(login: str) -> str:
    """The stored form of a sign-in name: lowercased, and within the allowed shape."""
    normalised = login.strip().lower()
    if not _LOGIN.fullmatch(normalised):
        raise InvalidInput(
            "The sign-in name must be 3 to 32 characters: letters, digits, dot, "
            "hyphen or underscore."
        )
    return normalised


def clean_display_name(display_name: str) -> str:
    cleaned = display_name.strip()
    if not cleaned or len(cleaned) > MAX_DISPLAY_NAME_LENGTH:
        raise InvalidInput(f"The name must be 1 to {MAX_DISPLAY_NAME_LENGTH} characters long.")
    return cleaned


class UserDirectory:
    """Finds, creates and changes users."""

    def __init__(self, session: Session, *, clock: Clock) -> None:
        self._session = session
        self._clock = clock

    def is_empty(self) -> bool:
        return self._session.scalar(select(func.count()).select_from(User)) == 0

    def get(self, user_id: str) -> User:
        user = self._session.get(User, user_id)
        if user is None:
            raise NotFound("No such account.")
        return user

    def by_login(self, login: str) -> User | None:
        return self._session.scalar(select(User).where(User.login == login))

    def all(self) -> list[User]:
        return list(self._session.scalars(select(User).order_by(User.created_at, User.login)))

    def create(
        self, *, display_name: str, login: str, role: Role, password_hash: str | None = None
    ) -> User:
        """Add a user. Without a password hash the account waits for its setup link."""
        login = normalise_login(login)
        if self.by_login(login) is not None:
            raise Conflict("That sign-in name is already in use.")
        now = self._clock()
        user = User(
            id=new_id(),
            login=login,
            display_name=clean_display_name(display_name),
            password_hash=password_hash,
            role=role,
            created_at=now,
            password_changed_at=now if password_hash is not None else None,
        )
        self._session.add(user)
        self._session.flush()
        return user

    def set_password(self, user: User, password_hash: str) -> None:
        user.password_hash = password_hash
        user.password_changed_at = self._clock()

    def disable(self, user: User, *, actor: User) -> None:
        """Stop ``user`` from signing in. Nothing they own is touched.

        Both refusals protect the same thing: an installation must always be
        left with an administrator who can sign in.
        """
        if user.id == actor.id:
            raise Conflict("You cannot disable your own account.")
        if _is_active_administrator(user) and not self._has_another_active_administrator(user):
            raise Conflict("The last active administrator cannot be disabled.")
        if user.disabled_at is None:
            user.disabled_at = self._clock()

    def enable(self, user: User) -> None:
        user.disabled_at = None

    def _has_another_active_administrator(self, user: User) -> bool:
        others = select(func.count()).where(
            User.id != user.id,
            User.role == Role.ADMINISTRATOR,
            User.disabled_at.is_(None),
            User.password_hash.is_not(None),
        )
        return bool(self._session.scalar(others))


def _is_active_administrator(user: User) -> bool:
    return user.role is Role.ADMINISTRATOR and user.status is AccountStatus.ACTIVE


__all__ = ["MAX_DISPLAY_NAME_LENGTH", "UserDirectory", "clean_display_name", "normalise_login"]
