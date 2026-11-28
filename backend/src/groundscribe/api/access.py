"""The access check: a request outside the public paths needs a live session.

Installed through the guard in :mod:`groundscribe.api.app`, so it covers every
route, including ones added later and paths that do not exist. The session is
looked up on every request; one that was revoked, has expired, or belongs to a
disabled account is refused on the very next request.
"""

from __future__ import annotations

from fastapi import Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from groundscribe.accounts.sessions import Identity, authenticate
from groundscribe.api.deps import UNAUTHENTICATED, get_runtime
from groundscribe.api.session_cookie import SESSION_COOKIE


def identify(request: Request) -> Identity | None:
    """Who the request's session cookie signs in, if anyone."""
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    return authenticate(get_runtime(request), token)


async def require_session(request: Request) -> Response | None:
    """Refuse with 401 unless the request carries a live session.

    The identity is left on the request for the route's dependencies, so the
    session is looked up once.
    """
    identity = await run_in_threadpool(identify, request)
    if identity is None:
        return JSONResponse(status_code=401, content={"detail": UNAUTHENTICATED})
    request.state.identity = identity
    return None


__all__ = ["identify", "require_session"]
