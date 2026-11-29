"""The MCP server and the ASGI application that carries it.

**Stateless, with plain JSON answers.** Every call stands alone: no server
session is kept, and no stream is opened. A program that speaks the protocol
sends each request with its access key and reads one JSON reply, so a restart,
a second server process or a proxy that cuts long connections changes nothing.

**Host and origin checks are off, on purpose.** The SDK, left to its defaults,
accepts only ``localhost`` and ``127.0.0.1`` as the ``Host`` of a request (a
guard against a web page reaching a local server through DNS rebinding). This
application is installed on any host name its owner chooses, so that list would
refuse it. The attack needs ambient credentials to ride on, and there are none:
every request must carry an access key in a header, which a page in a browser
cannot add to a request it makes to another origin, and no cookie is read.

**Mounted at a path of its own, not under a prefix.** ``/mcp`` is a route, so
the address a program is given works without a redirect to ``/mcp/``, which
some clients do not follow with the header they were given.

The SDK's session manager runs the server's tasks and can be run only once, so
it is built with the application and run by the application's lifespan.
"""

from __future__ import annotations

import logging
import re
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager, contextmanager

from mcp.server.mcpserver import MCPServer
from mcp.server.transport_security import TransportSecuritySettings
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import JSONResponse, Response
from starlette.types import Receive, Scope, Send

from groundscribe import __version__
from groundscribe.api.body_limit import BodyRule
from groundscribe.app.runtime import RuntimeFactory
from groundscribe.importing.limits import MAX_CALL_BYTES
from groundscribe.mcp_server.descriptions import INSTRUCTIONS, UPLOAD_PATH
from groundscribe.mcp_server.tools import register_tools

SERVER_NAME = "groundscribe"
PATH = "/mcp"

CALL_TOO_LARGE = (
    f"The call is too large: a call can carry up to {MAX_CALL_BYTES // 1024 // 1024} MB. "
    f"Send larger files through POST {UPLOAD_PATH} and name them by upload_id."
)

#: The size a call to the protocol endpoint may be.
BODY_RULES = (BodyRule(re.compile(re.escape(PATH)), MAX_CALL_BYTES, CALL_TOO_LARGE),)


@contextmanager
def _root_logger_untouched() -> Iterator[None]:
    """Keep the SDK from configuring the root logger when a server is built.

    It calls ``logging.basicConfig``, which does nothing if the root logger has a
    handler. This application formats only its own records (see
    :mod:`groundscribe.observability.logging`) and does not let a library
    reformat everyone else's.
    """
    root = logging.getLogger()
    guard = logging.NullHandler()
    root.addHandler(guard)
    try:
        yield
    finally:
        root.removeHandler(guard)


NOT_RUNNING = "The MCP server is not running yet. Try again in a moment."


async def _refusal_as_json(_request: Request, exc: Exception) -> Response:
    """A refusal the framework raises, a body over the limit, as the JSON the API answers in."""
    assert isinstance(exc, HTTPException)
    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})


class McpEndpoint:
    """The server for one application: an ASGI app, and the lifespan that runs it."""

    def __init__(self, runtime_factory: RuntimeFactory) -> None:
        with _root_logger_untouched():
            self._server = MCPServer(
                SERVER_NAME, instructions=INSTRUCTIONS, version=__version__, log_level="WARNING"
            )
        register_tools(self._server, runtime_factory)
        self._app = self._server.streamable_http_app(
            streamable_http_path=PATH,
            json_response=True,
            stateless_http=True,
            transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=False),
            max_request_body_size=MAX_CALL_BYTES,
        )
        self._app.add_exception_handler(HTTPException, _refusal_as_json)
        self._running = False

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        """Serve the call; or say the server is not running, which is so when nothing ran the
        application's lifespan, instead of failing with no sentence."""
        if not self._running:
            refusal = JSONResponse(status_code=503, content={"detail": NOT_RUNNING})
            await refusal(scope, receive, send)
            return
        await self._app(scope, receive, send)

    @asynccontextmanager
    async def running(self) -> AsyncIterator[None]:
        """Run the server's tasks for as long as the application is up."""
        async with self._server.session_manager.run():
            self._running = True
            try:
                yield
            finally:
                self._running = False


__all__ = ["BODY_RULES", "NOT_RUNNING", "PATH", "SERVER_NAME", "McpEndpoint"]
