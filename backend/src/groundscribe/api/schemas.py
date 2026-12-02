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


class Refusal(BaseModel):
    """Why a request was refused, as a sentence for the person at the screen."""

    detail: str
    #: The input the refusal is about, named as the request names it. Absent
    #: when the refusal is not about one input.
    field: str | None = None


class InvalidField(BaseModel):
    """One place in a request that does not have the shape the route accepts."""

    loc: list[str | int]
    msg: str
    type: str


class InvalidRequest(BaseModel):
    """A request refused as invalid.

    ``detail`` is a sentence, with ``field``, when a rule of the application
    refused a value; it is a list when the request did not have the route's
    shape at all.
    """

    detail: str | list[InvalidField]
    field: str | None = None


#: How refusals are described in the contract, for every route that can refuse.
REFUSALS: dict[int | str, dict[str, Any]] = {
    "4XX": {"model": Refusal, "description": "The request was refused; `detail` says why."},
    422: {"model": InvalidRequest, "description": "The request is not valid."},
    503: {"model": Refusal, "description": "The database is busy; try again."},
}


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
    #: The installation's lifetimes, so the web app states the real ones: a
    #: session ends after this many days without use, and a setup or reset
    #: link works for this many hours.
    session_idle_days: int
    setup_link_hours: int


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
    #: When the session ends however much it is used. It ends sooner if it
    #: goes unused for the idle limit.
    expires_at: datetime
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
    #: Whether the link sets a first password or replaces one.
    purpose: TokenPurpose
    expires_at: datetime


class JobOut(BaseModel):
    """A background job, as shown to its owner."""

    model_config = ConfigDict(from_attributes=True)

    id: str
    kind: str
    status: JobStatus
    project_id: str | None
    #: The article the work is for; ``null`` for work that is for none (reading a source).
    article_id: str | None
    result: dict[str, Any]
    error_type: str | None
    error_message: str | None
    created_at: datetime
    completed_at: datetime | None


__all__ = [
    "REFUSALS",
    "AdminUserOut",
    "AuthStatus",
    "ChangePasswordRequest",
    "CreateUserRequest",
    "InvalidField",
    "InvalidRequest",
    "IssuedSetupToken",
    "JobOut",
    "Refusal",
    "RevokedSessions",
    "SessionOut",
    "SetPasswordRequest",
    "SetupAdminRequest",
    "SetupLinkOut",
    "SignInRequest",
    "UserOut",
]
