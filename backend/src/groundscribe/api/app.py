"""The FastAPI application.

Six things are decided here and nowhere else.

**Routes are protected by default.** Every request passes through one guard
(:func:`_guard`) that lets a short list of public paths through and hands
everything else to the application's access check. A route added later is
covered without anyone remembering to ask.

**Requests that change something are checked for forgery.** The same guard
applies the CSRF checks to every such request, public paths included. The one
exception is ``/mcp``: it is opened by an access key in a header and never by
a cookie, so there is nothing for a forged request to ride on. The guard sends
those paths to the key check instead of the session check, and the other way
round, so a key never opens a route of the API and a session never opens ``/mcp``.

**Failures keep the distinction the domain already draws.** Each domain
exception is mapped to the status it earns, with its own message, so a precise
refusal does not reach the client as "something broke".

**A busy database is 503, not 500.** Waiting is the whole remedy, and the
response says so.

**Nothing is cached or sniffed.** Every response says ``no-store`` and
``nosniff``: what the API returns is one person's data at one moment.

**A request body has a size limit**, enforced as the bytes arrive, so nothing
larger is ever handed to a parser. The routes that add a file or pasted text
have a larger one of their own.

The application serves no interactive documentation. The contract is a file in
the repository (see :mod:`groundscribe.api.openapi`); pages that describe every
route and load their scripts from another site have no place in an installation.
"""

from __future__ import annotations

import math
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.exc import IntegrityError, OperationalError
from starlette.routing import Route

from groundscribe import __version__
from groundscribe.accounts import errors as account_errors
from groundscribe.api.body_limit import MAX_BODY_BYTES, BodyLimit
from groundscribe.api.csrf import csrf_refusal, ensure_csrf_cookie
from groundscribe.api.http import HttpSettings, route_path
from groundscribe.api.key_access import is_key_path
from groundscribe.api.routes import (
    access_keys,
    admin,
    articles,
    auth,
    claims,
    comments,
    connections,
    documents,
    draft,
    jobs,
    mcp_uploads,
    projects,
    review,
    revision,
    revisions,
    setup,
    sources,
    tables,
    traces,
)
from groundscribe.api.schemas import REFUSALS
from groundscribe.app.runtime import RuntimeFactory
from groundscribe.db import BUSY_DETAIL, CONTENTION_MARKERS, is_contention, is_unique_violation
from groundscribe.document import InvalidDocument
from groundscribe.mcp_server import server as mcp
from groundscribe.sources import errors as source_errors

#: Decides whether a request may proceed: ``None`` to let it through, or the
#: response that refuses it.
AccessCheck = Callable[[Request], Awaitable[Response | None]]

TITLE = "groundscribe"
VERSION = __version__
DESCRIPTION = (
    "Write with every claim checked against your sources. Work that calls a model "
    "is queued for a worker rather than done in the request."
)

#: Paths served without an access check: what a load balancer or a signed-out
#: browser must be able to reach.
PUBLIC_PATHS: frozenset[str] = frozenset(
    {"/health", "/auth/status", "/auth/sign-in", "/setup/admin"}
)

#: Public paths that end in a value: a one-time link's token is its own proof.
PUBLIC_PREFIXES: tuple[str, ...] = ("/setup/tokens/",)

#: Domain failures and the status each deserves. Mapped as data so the reason
#: for a code is stated once, next to the exception that earns it.
DOMAIN_STATUS: tuple[tuple[type[Exception], int], ...] = (
    # Also what somebody else's row answers, so an identifier reveals nothing.
    (account_errors.NotFound, 404),
    (account_errors.InvalidCredentials, 401),
    (account_errors.AccountDisabled, 403),
    (account_errors.AdministratorRequired, 403),
    (account_errors.WrongPassword, 400),
    (account_errors.InvalidInput, 422),
    (account_errors.Conflict, 409),
    (InvalidDocument, 422),
    (source_errors.TooLarge, 413),
)

#: How long a client is asked to wait before trying again.
RETRY_AFTER_SECONDS = 5

#: What a unique constraint the code did not check for first is reported as:
#: two requests made the same thing at the same moment, and this one lost.
CONFLICT_DETAIL = (
    "This conflicts with a change made a moment ago. Nothing was changed; reload and try again."
)

#: Sent with every response. What the API returns is one person's data at one
#: moment: a browser or proxy must not keep it, nor guess at its type.
RESPONSE_HEADERS = {"X-Content-Type-Options": "nosniff", "Cache-Control": "no-store"}

router = APIRouter()


class Health(BaseModel):
    """What ``GET /health`` answers."""

    status: str
    version: str


@router.get("/health", tags=["system"], operation_id="get_health")
def health() -> Health:
    """Whether the application is up. Touches nothing, so it answers while busy."""
    return Health(status="ok", version=VERSION)


def create_app(
    *,
    runtime_factory: RuntimeFactory,
    access_check: AccessCheck | None = None,
    key_check: AccessCheck | None = None,
    http_settings: HttpSettings | None = None,
) -> FastAPI:
    """Build the API around a way of getting a runtime.

    ``access_check`` is asked about every request outside the public paths and
    ``/mcp``, ``key_check`` about every request to ``/mcp``. Without one the
    guard lets those paths through, which is what a test of something else wants
    and what a served application must not do. Routes and tools that act for a
    user refuse regardless.

    The MCP server's tasks run in this application's lifespan, which a server
    started on it runs and a mounting application must run (see
    :func:`~groundscribe.api.site.create_site`); a server cannot be run twice, so
    each application builds its own.
    """
    endpoint = mcp.McpEndpoint(runtime_factory)

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        async with endpoint.running():
            yield

    app = FastAPI(
        title=TITLE,
        version=VERSION,
        description=DESCRIPTION,
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        lifespan=lifespan,
    )
    app.state.runtime_factory = runtime_factory
    app.state.access_check = access_check
    app.state.key_check = key_check
    app.state.http_settings = http_settings or HttpSettings()
    app.include_router(router)
    for routes in (
        auth.router,
        setup.router,
        admin.router,
        jobs.router,
        projects.router,
        articles.router,
        documents.router,
        revisions.router,
        sources.router,
        tables.router,
        claims.router,
        comments.router,
        draft.router,
        revision.router,
        review.router,
        traces.project_router,
        traces.settings_router,
        connections.router,
        access_keys.router,
        mcp_uploads.router,
    ):
        app.include_router(routes, responses=REFUSALS)
    # A route, not a mount: a mount answers its bare path with a redirect to the one with a slash.
    app.router.routes.append(Route(mcp.PATH, endpoint, methods=["POST"]))
    # Added before the guard, so it runs inside it: a signed-out client is told
    # 401 whatever it sends, and a refusal for size carries the guard's headers.
    app.add_middleware(
        BodyLimit,
        max_bytes=MAX_BODY_BYTES,
        rules=(*sources.BODY_RULES, *mcp_uploads.BODY_RULES, *mcp.BODY_RULES),
    )
    app.middleware("http")(_guard)
    register_domain_errors(app, DOMAIN_STATUS)
    app.add_exception_handler(account_errors.TooManyAttempts, _paused_handler)
    app.add_exception_handler(RequestValidationError, _validation_handler)
    app.add_exception_handler(OperationalError, _contention_handler)
    app.add_exception_handler(IntegrityError, _unique_conflict_handler)
    return app


def is_public(path: str) -> bool:
    """Whether ``path`` is served without a session."""
    return path in PUBLIC_PATHS or path.startswith(PUBLIC_PREFIXES)


async def _guard(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    """Put every request through the access check and the forgery check.

    Middleware rather than a dependency: a dependency protects the routes that
    remember to ask for it. This covers everything, including paths that do not
    exist, so an unknown URL tells an unauthenticated caller nothing either.

    The access check comes first, so a signed-out client is always told 401,
    whatever else is wrong with its request.
    """
    response = await _refusal(request) or await call_next(request)
    if not is_key_path(route_path(request)):
        ensure_csrf_cookie(request, response)
    for header, value in RESPONSE_HEADERS.items():
        response.headers.setdefault(header, value)
    return response


async def _refusal(request: Request) -> Response | None:
    """The response that turns the request away at the door, if anything does."""
    path = route_path(request)
    if is_key_path(path):
        return await _checked(request, request.app.state.key_check)
    if not is_public(path):
        refusal = await _checked(request, request.app.state.access_check)
        if refusal is not None:
            return refusal
    return csrf_refusal(request)


async def _checked(request: Request, check: AccessCheck | None) -> Response | None:
    """What ``check`` says of the request; nothing, where there is no check."""
    if check is None:
        return None
    try:
        return await check(request)
    except OperationalError as exc:
        # Raised here, outside the routes, it would pass every exception
        # handler and reach the client as a bare 500.
        return _contention_handler(request, exc)


def register_domain_errors(app: FastAPI, statuses: tuple[tuple[type[Exception], int], ...]) -> None:
    """Render each listed exception as the status it earns, with its own message."""
    for exception_type, status in statuses:
        app.add_exception_handler(exception_type, _handler(status))


def _handler(status: int) -> Callable[[Request, Exception], JSONResponse]:
    def handle(_request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(status_code=status, content=_refusal_body(exc))

    return handle


def _refusal_body(exc: Exception) -> dict[str, str]:
    """The refusal's sentence, and the input it is about when it is about one."""
    body = {"detail": str(exc)}
    field: str | None = getattr(exc, "field", None)
    if field is not None:
        body["field"] = field
    return body


def _paused_handler(_request: Request, exc: Exception) -> JSONResponse:
    """A paused password check is 429, with how long to wait."""
    assert isinstance(exc, account_errors.TooManyAttempts)
    return JSONResponse(
        status_code=429,
        content=_refusal_body(exc),
        headers={"Retry-After": str(math.ceil(exc.retry_after.total_seconds()))},
    )


def _validation_handler(_request: Request, exc: Exception) -> JSONResponse:
    """A malformed body is 422, described without repeating what was sent.

    The framework's own answer echoes the offending input, and the input to
    these routes includes passwords.
    """
    assert isinstance(exc, RequestValidationError)
    problems = [
        {"loc": list(error["loc"]), "msg": error["msg"], "type": error["type"]}
        for error in exc.errors()
    ]
    return JSONResponse(status_code=422, content={"detail": problems})


def _contention_handler(_request: Request, exc: Exception) -> JSONResponse:
    """Report a database somebody else is holding as busy, and nothing else.

    Anything else wearing the same exception class is re-raised unchanged: a
    missing table is not a condition that clears while a person waits.
    """
    if not isinstance(exc, OperationalError) or not is_contention(exc):
        raise exc
    return JSONResponse(
        status_code=503,
        content={"detail": BUSY_DETAIL},
        headers={"Retry-After": str(RETRY_AFTER_SECONDS)},
    )


def _unique_conflict_handler(_request: Request, exc: Exception) -> JSONResponse:
    """Two requests made the same thing at once: tell the one that lost, as 409.

    Only a unique constraint means that. Any other broken constraint is a
    defect, and is re-raised to be reported as one.
    """
    assert isinstance(exc, IntegrityError)
    if not is_unique_violation(exc):
        raise exc
    return JSONResponse(status_code=409, content={"detail": CONFLICT_DETAIL})


__all__ = [
    "BUSY_DETAIL",
    "CONFLICT_DETAIL",
    "CONTENTION_MARKERS",
    "DESCRIPTION",
    "DOMAIN_STATUS",
    "MAX_BODY_BYTES",
    "PUBLIC_PATHS",
    "PUBLIC_PREFIXES",
    "RESPONSE_HEADERS",
    "RETRY_AFTER_SECONDS",
    "TITLE",
    "VERSION",
    "AccessCheck",
    "Health",
    "RuntimeFactory",
    "create_app",
    "is_public",
    "register_domain_errors",
]
