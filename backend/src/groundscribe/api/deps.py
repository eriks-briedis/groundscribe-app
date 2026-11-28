"""What a route asks for: the runtime, and a transaction scoped to the request.

A route that writes takes a :data:`SessionDep`; one that only reads takes a
:data:`ReadSessionDep`. Either way the transaction ends *before* the response is
sent, so a client that has been told "saved" can read its write back in its very
next request — and a commit that fails becomes an error response rather than a
success followed by nothing.
"""

from __future__ import annotations

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from groundscribe.app.runtime import Runtime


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

__all__ = [
    "ReadSessionDep",
    "RuntimeDep",
    "SessionDep",
    "get_read_session",
    "get_runtime",
    "get_session",
]
