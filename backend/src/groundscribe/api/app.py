"""The FastAPI application.

Four things are decided here and nowhere else.

**Routes are protected by default.** Every request passes through one guard
(:func:`_guard`) that lets a short list of public paths through and hands
everything else to the application's access check. A route added later is
covered without anyone remembering to ask.

**Requests that change something are checked for forgery.** The same guard
applies the CSRF checks to every such request, public paths included.

**Failures keep the distinction the domain already draws.** Each domain
exception is mapped to the status it earns, with its own message, so a precise
refusal does not reach the client as "something broke".

**A busy database is 503, not 500.** Waiting is the whole remedy, and the
response says so.
"""

from __future__ import annotations

import math
from collections.abc import Awaitable, Callable

from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.exc import OperationalError

from groundscribe.accounts import errors as account_errors
from groundscribe.api.csrf import csrf_refusal, ensure_csrf_cookie
from groundscribe.api.http import HttpSettings, route_path
from groundscribe.api.routes import admin, auth, documents, jobs, projects, revisions, setup
from groundscribe.app.runtime import Runtime
from groundscribe.document import InvalidDocument

#: How the app gets its runtime: a real deployment hands over the process-wide
#: one, a test the one bound to its own database.
RuntimeFactory = Callable[[], Runtime]

#: Decides whether a request may proceed: ``None`` to let it through, or the
#: response that refuses it.
AccessCheck = Callable[[Request], Awaitable[Response | None]]

TITLE = "groundscribe"
VERSION = "0.1.0"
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
)

#: What a database says when it is *held*, rather than broken.
#:
#: Matched on the driver's own words because both supported databases report
#: contention through the exception class they use for everything else. Treating
#: every ``OperationalError`` as contention would tell someone whose schema is
#: missing to try again, forever.
CONTENTION_MARKERS: tuple[str, ...] = (
    "database is locked",
    "database table is locked",
    "lock timeout",
    "deadlock detected",
)

#: How long a client is asked to wait before trying again.
RETRY_AFTER_SECONDS = 5

#: Written here rather than taken from the exception, whose message is a SQL
#: statement and a link to driver documentation.
BUSY_DETAIL = "the database is busy. Nothing was changed; try again in a moment."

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
    http_settings: HttpSettings | None = None,
) -> FastAPI:
    """Build the API around a way of getting a runtime.

    ``access_check`` is asked about every request outside the public paths.
    Without one the guard lets every path through, which is what a test of
    something else wants and what a served application must not do. Routes
    that act for a signed-in user refuse regardless.
    """
    app = FastAPI(title=TITLE, version=VERSION, description=DESCRIPTION)
    app.state.runtime_factory = runtime_factory
    app.state.access_check = access_check
    app.state.http_settings = http_settings or HttpSettings()
    for routes in (
        router,
        auth.router,
        setup.router,
        admin.router,
        jobs.router,
        projects.router,
        documents.router,
        revisions.router,
    ):
        app.include_router(routes)
    app.middleware("http")(_guard)
    register_domain_errors(app, DOMAIN_STATUS)
    app.add_exception_handler(account_errors.TooManyAttempts, _paused_handler)
    app.add_exception_handler(RequestValidationError, _validation_handler)
    app.add_exception_handler(OperationalError, _contention_handler)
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
    check: AccessCheck | None = request.app.state.access_check
    if check is not None and not is_public(route_path(request)):
        refusal = await check(request)
        if refusal is not None:
            return refusal
    response = csrf_refusal(request) or await call_next(request)
    ensure_csrf_cookie(request, response)
    return response


def register_domain_errors(app: FastAPI, statuses: tuple[tuple[type[Exception], int], ...]) -> None:
    """Render each listed exception as the status it earns, with its own message."""
    for exception_type, status in statuses:
        app.add_exception_handler(exception_type, _handler(status))


def _handler(status: int) -> Callable[[Request, Exception], JSONResponse]:
    def handle(_request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(status_code=status, content={"detail": str(exc)})

    return handle


def _paused_handler(_request: Request, exc: Exception) -> JSONResponse:
    """A paused sign-in is 429, with how long to wait."""
    assert isinstance(exc, account_errors.TooManyAttempts)
    return JSONResponse(
        status_code=429,
        content={"detail": str(exc)},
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
    origin = getattr(exc, "orig", exc)
    if not any(marker in str(origin).lower() for marker in CONTENTION_MARKERS):
        raise exc
    return JSONResponse(
        status_code=503,
        content={"detail": BUSY_DETAIL},
        headers={"Retry-After": str(RETRY_AFTER_SECONDS)},
    )


__all__ = [
    "BUSY_DETAIL",
    "CONTENTION_MARKERS",
    "DESCRIPTION",
    "DOMAIN_STATUS",
    "PUBLIC_PATHS",
    "PUBLIC_PREFIXES",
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
