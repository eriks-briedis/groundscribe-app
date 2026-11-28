"""What a route asks for: the runtime, a transaction, and who is asking.

A route that writes takes a :data:`SessionDep`; one that only reads takes a
:data:`ReadSessionDep`. Either way the transaction ends *before* the response is
sent, so a client that has been told "saved" can read its write back in its very
next request — and a commit that fails becomes an error response rather than a
success followed by nothing.

A route that acts for a person takes :data:`CurrentUser`, and one that manages
accounts takes :data:`AdminUser`. Both read the identity the access check
established; neither looks the session up again.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from groundscribe.accounts.enums import Role
from groundscribe.accounts.errors import AdministratorRequired
from groundscribe.accounts.models import User
from groundscribe.accounts.sessions import Identity
from groundscribe.app.runtime import Runtime

UNAUTHENTICATED = "Sign in to continue."


def get_runtime(request: Request) -> Runtime:
    """The application's runtime, as the app was built with it."""
    runtime: Runtime = request.app.state.runtime_factory()
    return runtime


RuntimeDep = Annotated[Runtime, Depends(get_runtime)]


def get_session(runtime: RuntimeDep) -> Iterator[Session]:
    """A session for one request: committed on success, rolled back on an error."""
    with runtime.transaction() as session:
        yield session


def get_read_session(runtime: RuntimeDep) -> Iterator[Session]:
    """A session for a request that only reads; it never waits on a writer."""
    with runtime.read_transaction() as session:
        yield session


SessionDep = Annotated[Session, Depends(get_session, scope="function")]
ReadSessionDep = Annotated[Session, Depends(get_read_session, scope="function")]


def get_identity(request: Request) -> Identity:
    """The signed-in user and session the access check found for this request.

    Refuses when there is none, so a route that asks for a user stays closed
    even in an application built without an access check.
    """
    identity: Identity | None = getattr(request.state, "identity", None)
    if identity is None:
        raise HTTPException(status_code=401, detail=UNAUTHENTICATED)
    return identity


IdentityDep = Annotated[Identity, Depends(get_identity)]


def get_current_user(identity: IdentityDep) -> User:
    return identity.user


CurrentUser = Annotated[User, Depends(get_current_user)]


def get_admin_user(user: CurrentUser) -> User:
    if user.role is not Role.ADMINISTRATOR:
        raise AdministratorRequired()
    return user


AdminUser = Annotated[User, Depends(get_admin_user)]

__all__ = [
    "UNAUTHENTICATED",
    "AdminUser",
    "CurrentUser",
    "IdentityDep",
    "ReadSessionDep",
    "RuntimeDep",
    "SessionDep",
    "get_admin_user",
    "get_current_user",
    "get_identity",
    "get_read_session",
    "get_runtime",
    "get_session",
]
