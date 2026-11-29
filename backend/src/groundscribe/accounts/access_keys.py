"""Access keys: how a program, such as a writer's coding assistant, acts for one user.

A key is a random token, shown once and stored as its SHA-256 only, like a
session's. It differs from a session in what it may do and for how long: it
opens the ``/mcp`` paths and nothing else, it does not expire, and it lasts
until its owner revokes it or an administrator disables the account. A new
password does not end it, because a key is not a password and is not derived
from one.
"""

from __future__ import annotations

import unicodedata
from dataclasses import dataclass
from datetime import timedelta

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from groundscribe.accounts.context import AccountRuntime, Clock
from groundscribe.accounts.errors import InvalidInput
from groundscribe.accounts.models import AccessKey, User
from groundscribe.accounts.ownership import load_owned
from groundscribe.accounts.tokens import hash_token, new_id, new_token
from groundscribe.db import serialise
from groundscribe.observability.logging import Correlation, event_logger

#: What every key starts with, so that a person or a secret scanner can tell it from other tokens.
KEY_PREFIX = "gsk_"

#: How much of a key a list shows. The key's own characters begin after ``KEY_PREFIX``.
SHOWN_LENGTH = len(KEY_PREFIX) + 4

MAX_KEYS_PER_USER = 10
MAX_NAME_LENGTH = 80

#: ``last_used_at`` is written at most this often, so that a busy program does not
#: make a database write of every call.
TOUCH_INTERVAL = timedelta(minutes=1)

_log = event_logger(__name__)


@dataclass(frozen=True)
class NewKey:
    """A key that was just made: the only moment its token exists in the clear."""

    row: AccessKey
    token: str


@dataclass(frozen=True)
class KeyIdentity:
    """Who a request is from, and through which key."""

    user: User
    key_id: str


def clean_name(raw: str) -> str:
    """A key's name as it is stored: trimmed, 1 to 80 characters, no control characters."""
    name = raw.strip()
    if not name or len(name) > MAX_NAME_LENGTH:
        raise InvalidInput(
            f"The name must be 1 to {MAX_NAME_LENGTH} characters long.", field="name"
        )
    if any(unicodedata.category(char) in {"Cc", "Zl", "Zp"} for char in name):
        raise InvalidInput("The name contains characters it cannot have.", field="name")
    return name


class AccessKeyStore:
    """The access_keys table, as its owner sees it. Bound to a session; never commits."""

    def __init__(self, session: Session, *, clock: Clock) -> None:
        self._session = session
        self._clock = clock

    def create(self, user: User, name: str) -> NewKey:
        """Make a key for ``user``, if they have fewer than :data:`MAX_KEYS_PER_USER`."""
        cleaned = clean_name(name)
        # A rule about several rows: two requests at once must not both pass it.
        serialise(self._session, f"access-keys:{user.id}")
        if len(self.listing(user.id)) >= MAX_KEYS_PER_USER:
            raise InvalidInput(
                f"You can have up to {MAX_KEYS_PER_USER} access keys. Revoke one to make another."
            )
        token = KEY_PREFIX + new_token()
        row = AccessKey(
            id=new_id(),
            user_id=user.id,
            name=cleaned,
            token_hash=hash_token(token),
            prefix=token[:SHOWN_LENGTH],
            created_at=self._clock(),
        )
        self._session.add(row)
        self._session.flush()
        _log.info("access_key.created", Correlation(user_id=user.id), key_id=row.id)
        return NewKey(row=row, token=token)

    def listing(self, user_id: str) -> list[AccessKey]:
        """The user's keys, oldest first."""
        return list(
            self._session.scalars(
                select(AccessKey)
                .where(AccessKey.user_id == user_id)
                .order_by(AccessKey.created_at, AccessKey.id)
            )
        )

    def revoke(self, user: User, key_id: str) -> None:
        """Delete the user's key. Another user's key, and one that is not there, are not found."""
        row = load_owned(self._session, AccessKey, key_id, owner=user, what="access key")
        self._session.delete(row)
        self._session.flush()
        _log.info("access_key.revoked", Correlation(user_id=user.id), key_id=key_id)


def authenticate_key(runtime: AccountRuntime, token: str) -> KeyIdentity | None:
    """Who ``token`` acts for, or nobody.

    Read in a transaction that takes no write lock; ``last_used_at`` is advanced
    in a second, short one, and only when it is stale enough to be worth it. A
    key of a disabled account is refused, as a session is.
    """
    if not token.startswith(KEY_PREFIX):
        return None
    with runtime.read_transaction() as session:
        found = session.execute(
            select(AccessKey, User)
            .join(User, User.id == AccessKey.user_id)
            .where(AccessKey.token_hash == hash_token(token), User.disabled_at.is_(None))
        ).first()
    if found is None:
        return None
    row, user = found
    now = runtime.clock()
    if row.last_used_at is None or now - row.last_used_at >= TOUCH_INTERVAL:
        with runtime.transaction() as session:
            # An update, not a load: a key revoked since it was read is simply not touched.
            session.execute(
                update(AccessKey).where(AccessKey.id == row.id).values(last_used_at=now)
            )
    return KeyIdentity(user=user, key_id=row.id)


__all__ = [
    "KEY_PREFIX",
    "MAX_KEYS_PER_USER",
    "MAX_NAME_LENGTH",
    "TOUCH_INTERVAL",
    "AccessKeyStore",
    "KeyIdentity",
    "NewKey",
    "authenticate_key",
    "clean_name",
]
