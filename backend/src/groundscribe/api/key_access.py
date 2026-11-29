"""The access check for ``/mcp``: a request needs a live access key, and nothing else counts.

Installed through the guard in :mod:`groundscribe.api.app`, beside the session
check and in place of it on these paths. The two never mix: a key is read only
from the ``Authorization`` header and opens only ``/mcp``, and a session cookie
is not looked at there. A request that sends no cookie has nothing a web page
could ride on, which is why the forgery check does not apply to these paths.
"""

from __future__ import annotations

from fastapi import HTTPException, Request, Response
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import JSONResponse

from groundscribe.accounts.access_keys import KeyIdentity, authenticate_key
from groundscribe.api.deps import get_runtime

MCP_PREFIX = "/mcp"

KEY_REQUIRED = (
    "Send a valid access key as 'Authorization: Bearer gsk_…'. "
    "Make one in Settings, under Access keys."
)

_SCHEME = "bearer "


def is_key_path(path: str) -> bool:
    """Whether ``path`` is one of the paths an access key opens, and a session does not."""
    return path == MCP_PREFIX or path.startswith(f"{MCP_PREFIX}/")


def bearer_token(request: Request) -> str | None:
    """The key the request offers, if its ``Authorization`` header offers one."""
    header = request.headers.get("authorization", "").strip()
    if header[: len(_SCHEME)].lower() != _SCHEME:
        return None
    return header[len(_SCHEME) :].strip() or None


async def require_access_key(request: Request) -> Response | None:
    """Refuse with 401 unless the request carries a key that is live.

    The identity is left on the request, as ``access_key`` and never as the
    session's ``identity``, so that no route that takes a signed-in user can be
    reached with a key.
    """
    token = bearer_token(request)
    identity = (
        None
        if token is None
        else await run_in_threadpool(authenticate_key, get_runtime(request), token)
    )
    if identity is None:
        return JSONResponse(
            status_code=401,
            content={"detail": KEY_REQUIRED},
            headers={"WWW-Authenticate": "Bearer"},
        )
    request.state.access_key = identity
    return None


def get_key_identity(request: Request) -> KeyIdentity:
    """Who the access check found for this request, or 401 where nobody was looked for."""
    identity: KeyIdentity | None = getattr(request.state, "access_key", None)
    if identity is None:
        raise HTTPException(
            status_code=401, detail=KEY_REQUIRED, headers={"WWW-Authenticate": "Bearer"}
        )
    return identity


__all__ = [
    "KEY_REQUIRED",
    "MCP_PREFIX",
    "bearer_token",
    "get_key_identity",
    "is_key_path",
    "require_access_key",
]
