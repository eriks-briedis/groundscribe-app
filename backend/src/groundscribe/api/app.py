"""The FastAPI application.

Three things are decided here and nowhere else.

**Routes are protected by default.** Every request passes through one guard
(:func:`_guard`) that lets a short list of public paths through and hands
everything else to the application's access check. A route added later is
covered without anyone remembering to ask.

**Failures keep the distinction the domain already draws.** Each domain
exception is mapped to the status it earns, with its own message, so a precise
refusal does not reach the client as "something broke".

**A busy database is 503, not 500.** Waiting is the whole remedy, and the
response says so.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from sqlalchemy.exc import OperationalError

from groundscribe.app.runtime import Runtime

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
PUBLIC_PATHS: frozenset[str] = frozenset({"/health"})

#: Domain failures and the status each deserves. Mapped as data so the reason
#: for a code is stated once, next to the exception that earns it.
DOMAIN_STATUS: tuple[tuple[type[Exception], int], ...] = ()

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


@router.get("/health", tags=["system"])
def health() -> Health:
    """Whether the application is up. Touches nothing, so it answers while busy."""
    return Health(status="ok", version=VERSION)


def create_app(
    *, runtime_factory: RuntimeFactory, access_check: AccessCheck | None = None
) -> FastAPI:
    """Build the API around a way of getting a runtime.

    ``access_check`` is asked about every request outside :data:`PUBLIC_PATHS`.
    Without one the application is open, which is what a test of something else
    wants and what a served application must not be.
    """
    app = FastAPI(title=TITLE, version=VERSION, description=DESCRIPTION)
    app.state.runtime_factory = runtime_factory
    app.state.access_check = access_check
    app.include_router(router)
    app.middleware("http")(_guard)
    register_domain_errors(app, DOMAIN_STATUS)
    app.add_exception_handler(OperationalError, _contention_handler)
    return app


async def _guard(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
    """Put every request outside the public paths through the access check.

    Middleware rather than a dependency: a dependency protects the routes that
    remember to ask for it. This covers everything, including paths that do not
    exist, so an unknown URL tells an unauthenticated caller nothing either.
    """
    check: AccessCheck | None = request.app.state.access_check
    if check is not None and request.url.path not in PUBLIC_PATHS:
        refusal = await check(request)
        if refusal is not None:
            return refusal
    return await call_next(request)


def register_domain_errors(app: FastAPI, statuses: tuple[tuple[type[Exception], int], ...]) -> None:
    """Render each listed exception as the status it earns, with its own message."""
    for exception_type, status in statuses:
        app.add_exception_handler(exception_type, _handler(status))


def _handler(status: int) -> Callable[[Request, Exception], JSONResponse]:
    def handle(_request: Request, exc: Exception) -> JSONResponse:
        return JSONResponse(status_code=status, content={"detail": str(exc)})

    return handle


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
    "RETRY_AFTER_SECONDS",
    "TITLE",
    "VERSION",
    "AccessCheck",
    "Health",
    "RuntimeFactory",
    "create_app",
    "register_domain_errors",
]
