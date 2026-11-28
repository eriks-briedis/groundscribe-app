"""A limit on the size of a request body, enforced before anything parses it.

A document may be 2 MB (:mod:`groundscribe.document.validation`), but that rule
is applied to a body that has already been read and parsed. Without a limit on
the bytes themselves, a request of any size is buffered and handed to the JSON
parser first.

The limit is applied twice: to the length the request declares, which refuses
it before a byte is read, and to the bytes as they arrive, which covers a body
sent in chunks with no declared length.

A few routes take larger bodies on purpose (a file being added is a body of its
own). Each is named by a :class:`BodyRule`, so every other route keeps the one
limit.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass

from fastapi import HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from groundscribe.api.http import route_path

#: The largest body accepted. Above the largest document, with room for the
#: rest of a save request around it; far below what would trouble the process.
MAX_BODY_BYTES = 3 * 1024 * 1024

TOO_LARGE = "The request is too large. The limit is 3 MB."


@dataclass(frozen=True)
class BodyRule:
    """A larger limit for the requests to the paths ``path`` matches, with its own refusal."""

    path: re.Pattern[str]
    max_bytes: int
    message: str


class BodyLimit:
    """ASGI middleware that refuses a request body over ``max_bytes`` with 413.

    A request whose path a rule matches is held to that rule's limit instead.
    """

    def __init__(self, app: ASGIApp, *, max_bytes: int, rules: Sequence[BodyRule] = ()) -> None:
        self._app = app
        self._max_bytes = max_bytes
        self._rules = rules

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self._app(scope, receive, send)
            return
        limit, message = self._limit_for(scope)
        if _declared_length(scope) > limit:
            refusal = JSONResponse(status_code=413, content={"detail": message})
            await refusal(scope, receive, send)
            return

        received = 0

        async def counted() -> Message:
            nonlocal received
            event = await receive()
            if event["type"] == "http.request":
                received += len(event.get("body", b""))
                if received > limit:
                    # Raised into whatever is reading the body; the framework
                    # renders it, since no response has been started yet.
                    raise HTTPException(status_code=413, detail=message)
            return event

        await self._app(scope, counted, send)

    def _limit_for(self, scope: Scope) -> tuple[int, str]:
        path = route_path(Request(scope))
        for rule in self._rules:
            if rule.path.fullmatch(path):
                return rule.max_bytes, rule.message
        return self._max_bytes, TOO_LARGE


def _declared_length(scope: Scope) -> int:
    """The body length the request declares; zero when it declares none."""
    for name, value in scope["headers"]:
        if name == b"content-length" and value.isdigit():
            return int(value)
    return 0


__all__ = ["MAX_BODY_BYTES", "TOO_LARGE", "BodyLimit", "BodyRule"]
