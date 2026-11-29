"""The account tables: users, their sessions, one-time links and sign-in attempts.

No table here holds a password or a token. A password is stored as an argon2id
hash; a session or link token is stored as its SHA-256 hash, so a copy of the
database signs nobody in.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import Boolean, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from groundscribe.accounts.enums import AccountStatus, Role, TokenPurpose
from groundscribe.db import Base, UTCDateTime, enum_column


class User(Base):
    """One person who can sign in.

    ``login`` is stored lowercased, which is what makes it unique regardless of
    how it is typed. ``password_hash`` is empty until the setup link is used.
    Disabling sets ``disabled_at`` and removes nothing.
    """

    __tablename__ = "users"
    __table_args__ = (UniqueConstraint("login", name="uq_users_login"),)

    id: Mapped[str] = mapped_column(String, primary_key=True)
    login: Mapped[str] = mapped_column(String, nullable=False)
    display_name: Mapped[str] = mapped_column(String, nullable=False)
    password_hash: Mapped[str | None] = mapped_column(String, nullable=True)
    role: Mapped[Role] = mapped_column(enum_column(Role), nullable=False)
    disabled_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    password_changed_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)

    @property
    def status(self) -> AccountStatus:
        if self.disabled_at is not None:
            return AccountStatus.DISABLED
        if self.password_hash is None:
            return AccountStatus.PENDING
        return AccountStatus.ACTIVE


class UserSession(Base):
    """One signed-in browser.

    ``expires_at`` is the absolute end, fixed when the session opens.
    ``last_seen_at`` drives the idle limit. ``label`` is the short name shown
    in the list of sessions; ``user_agent`` is what it was derived from.
    """

    __tablename__ = "sessions"
    __table_args__ = (UniqueConstraint("token_hash", name="uq_sessions_token_hash"),)

    id: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", name="fk_sessions_user_id_users"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    last_seen_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)
    user_agent: Mapped[str] = mapped_column(String, nullable=False)
    label: Mapped[str] = mapped_column(String, nullable=False)


class AccessKey(Base):
    """A key that lets a program act for one user, on the ``/mcp`` paths only.

    ``token_hash`` is the SHA-256 of the whole key; the key itself is shown once,
    when it is made. ``prefix`` is its first characters, which is what a list
    shows so that a person can tell their keys apart. Revoking a key deletes the
    row, so a key that is in the table works.
    """

    __tablename__ = "access_keys"
    __table_args__ = (UniqueConstraint("token_hash", name="uq_access_keys_token_hash"),)

    id: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", name="fk_access_keys_user_id_users", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    name: Mapped[str] = mapped_column(String, nullable=False)
    token_hash: Mapped[str] = mapped_column(String, nullable=False)
    prefix: Mapped[str] = mapped_column(String, nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    last_used_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class SetupToken(Base):
    """A single-use link that lets its holder set one account's password."""

    __tablename__ = "setup_tokens"
    __table_args__ = (UniqueConstraint("token_hash", name="uq_setup_tokens_token_hash"),)

    id: Mapped[str] = mapped_column(String, primary_key=True)
    user_id: Mapped[str] = mapped_column(
        ForeignKey("users.id", name="fk_setup_tokens_user_id_users"), nullable=False, index=True
    )
    token_hash: Mapped[str] = mapped_column(String, nullable=False)
    purpose: Mapped[TokenPurpose] = mapped_column(enum_column(TokenPurpose), nullable=False)
    created_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(UTCDateTime, nullable=True)


class SignInAttempt(Base):
    """One attempt to sign in, kept only as long as throttling needs it.

    ``login`` is a keyed digest of what was typed, not the name and not a
    reference to a user: people type their password into the name field, and
    attempts against a name that does not exist are throttled exactly like the
    others, so the pause itself does not reveal which names are real.
    """

    __tablename__ = "sign_in_attempts"
    __table_args__ = (
        Index("ix_sign_in_attempts_login_attempted_at", "login", "attempted_at"),
        Index("ix_sign_in_attempts_client_address_attempted_at", "client_address", "attempted_at"),
    )

    id: Mapped[str] = mapped_column(String, primary_key=True)
    login: Mapped[str] = mapped_column(String, nullable=False)
    client_address: Mapped[str] = mapped_column(String, nullable=False)
    succeeded: Mapped[bool] = mapped_column(Boolean, nullable=False)
    attempted_at: Mapped[datetime] = mapped_column(UTCDateTime, nullable=False)


__all__ = ["AccessKey", "SetupToken", "SignInAttempt", "User", "UserSession"]
