"""The shapes the account and job routes accept and return.

No response model has a field for a password, a hash or a session token. The
one secret a response ever carries is a setup token, returned once to the
administrator who asked for it.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any

from pydantic import BaseModel, ConfigDict, Field

from groundscribe.accounts.enums import AccountStatus, Role, TokenPurpose
from groundscribe.jobs.enums import JobStatus

#: A bound on free text, far above any valid value. The real rules live in the
#: accounts package, which answers with a message a person can act on.
Text = Annotated[str, Field(max_length=1024)]


class UserOut(BaseModel):
    """A user, as shown to that user."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    login: str
    display_name: str
    role: Role


class AuthStatus(BaseModel):
    """What the web app needs to decide which screen to show first."""

    setup_required: bool
    user: UserOut | None


class SetupAdminRequest(BaseModel):
    display_name: Text
    login: Text
    password: Text


class SignInRequest(BaseModel):
    login: Text
    password: Text


class ChangePasswordRequest(BaseModel):
    current_password: Text
    new_password: Text


class SetPasswordRequest(BaseModel):
    password: Text


class SessionOut(BaseModel):
    """One of the signed-in user's own sessions."""

    id: str
    label: str
    created_at: datetime
    last_seen_at: datetime
    current: bool


class RevokedSessions(BaseModel):
    revoked: int


class SetupLinkOut(BaseModel):
    """Whose password a one-time link sets."""

    display_name: str
    login: str
    purpose: TokenPurpose


class AdminUserOut(BaseModel):
    """An account, as shown to an administrator."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    login: str
    display_name: str
    role: Role
    status: AccountStatus
    created_at: datetime


class CreateUserRequest(BaseModel):
    display_name: Text
    login: Text
    role: Role


class IssuedSetupToken(BaseModel):
    """A one-time link token. This response is the only place it ever appears."""

    user: AdminUserOut
    setup_token: str
    expires_at: datetime


class JobOut(BaseModel):
    """A background job, as shown to its owner."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    kind: str
    status: JobStatus
    project_id: str | None
    result: dict[str, Any]
    error_type: str | None
    error_message: str | None
    created_at: datetime
    completed_at: datetime | None


__all__ = [
    "AdminUserOut",
    "AuthStatus",
    "ChangePasswordRequest",
    "CreateUserRequest",
    "IssuedSetupToken",
    "JobOut",
    "RevokedSessions",
    "SessionOut",
    "SetPasswordRequest",
    "SetupAdminRequest",
    "SetupLinkOut",
    "SignInRequest",
    "UserOut",
]
