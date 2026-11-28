"""A limit on the size of a request body, enforced before anything parses it.

A document may be 2 MB (:mod:`groundscribe.document.validation`), but that rule
is applied to a body that has already been read and parsed. Without a limit on
the bytes themselves, a request of any size is buffered and handed to the JSON
parser first.

The limit is applied twice: to the length the request declares, which refuses
it before a byte is read, and to the bytes as they arrive, which covers a body
sent in chunks with no declared length.
"""

from __future__ import annotations

from fastapi import HTTPException
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

#: The largest body accepted. Above the largest document, with room for the
#: rest of a save request around it; far below what would trouble the process.
MAX_BODY_BYTES = 3 * 1024 * 1024

TOO_LARGE = "The request is too large. The limit is 3 MB."


class BodyLimit:
    """ASGI middleware that refuses a request body over ``max_bytes`` with 413."""

    def __init__(self, app: ASGIApp, *, max_bytes: int) -> None:
        self._app = app
        self._max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        if _declared_length(scope) > self._max_bytes:
            refusal = JSONResponse(status_code=413, content={"detail": TOO_LARGE})
            await refusal(scope, receive, send)
            return

        received = 0

        async def counted() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self._max_bytes:
                    # Raised into whatever is reading the body; the framework
                    # renders it, since no response has been started yet.
                    raise HTTPException(status_code=413, detail=TOO_LARGE)
            return message

        await self._app(scope, counted, send)


def _declared_length(scope: Scope) -> int:
    """The body length the request declares; zero when it declares none."""
    for name, value in scope["headers"]:
        if name == b"content-length" and value.isdigit():
            return int(value)
    return 0


__all__ = ["MAX_BODY_BYTES", "TOO_LARGE", "BodyLimit"]
