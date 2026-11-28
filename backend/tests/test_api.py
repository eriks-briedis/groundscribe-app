"""The application shell: health, the guard, status mapping, and request transactions."""

from __future__ import annotations

import importlib.metadata
from collections.abc import Iterator

import pytest
from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from sqlalchemy import event, text
from sqlalchemy.exc import OperationalError

from account_helpers import Browser, add_project, add_user
from groundscribe.api.app import (
    BUSY_DETAIL,
    MAX_BODY_BYTES,
    PUBLIC_PATHS,
    PUBLIC_PREFIXES,
    RETRY_AFTER_SECONDS,
    VERSION,
    create_app,
    register_domain_errors,
)
from groundscribe.api.deps import ReadSessionDep, RuntimeDep, SessionDep
from groundscribe.app.runtime import Runtime
from groundscribe.jobs.models import Job
from groundscribe.jobs.queue import JobQueue


class NotThere(Exception):
    """A stand-in domain failure."""


def _routes() -> APIRouter:
    """Routes that exercise the request-scoped dependencies."""
    router = APIRouter()

    @router.post("/queued/{kind}")
    def enqueue(kind: str, session: SessionDep) -> dict[str, str]:
        job = JobQueue(session).enqueue(kind=kind)
        if kind == "refused":
            raise NotThere(f"no such thing as {kind}")
        return {"id": job.id}

    @router.get("/queued/{job_id}")
    def read(job_id: str, session: ReadSessionDep) -> dict[str, str | None]:
        job = session.get(Job, job_id)
        return {"kind": job.kind if job is not None else None}

    @router.get("/busy")
    def busy() -> None:
        raise OperationalError("UPDATE jobs", {}, Exception("database is locked"))

    @router.get("/broken")
    def broken() -> None:
        raise OperationalError("SELECT 1", {}, Exception("no such table: jobs"))

    @router.post("/echo")
    def echo(body: dict[str, str]) -> dict[str, int]:
        return {"size": len(body["document"])}

    @router.post("/duplicate")
    def duplicate(session: SessionDep) -> None:
        for _ in range(2):
            add_user(session, "writer")

    @router.post("/orphan")
    def orphan(session: SessionDep) -> None:
        add_project(session, "p1", owner_id="nobody")

    @router.get("/secret-token")
    def secret(runtime: RuntimeDep) -> dict[str, str]:
        return {"round_trip": runtime.secrets.decrypt(runtime.secrets.encrypt("sk-test"))}

    return router


@pytest.fixture
def app(runtime: Runtime) -> FastAPI:
    application = create_app(runtime_factory=lambda: runtime)
    application.include_router(_routes())
    register_domain_errors(application, ((NotThere, 404),))
    return application


@pytest.fixture
def client(app: FastAPI) -> Browser:
    return Browser(app, raise_server_exceptions=False)


# ---------------------------------------------------------------- health


def test_health_answers_without_a_runtime() -> None:
    def no_runtime() -> Runtime:
        raise AssertionError("health must not need a runtime")

    response = TestClient(create_app(runtime_factory=no_runtime)).get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok", "version": VERSION}


# ---------------------------------------------------------------- the guard


async def _deny_everything(_request: Request) -> Response | None:
    return JSONResponse(status_code=401, content={"detail": "sign in first"})


def test_without_an_access_check_the_application_is_open(client: Browser) -> None:
    assert client.post("/queued/echo").status_code == 200


def test_every_route_is_behind_the_access_check_by_default(runtime: Runtime) -> None:
    app = create_app(runtime_factory=lambda: runtime, access_check=_deny_everything)
    app.include_router(_routes())

    @app.get("/added-later")
    def added_later() -> dict[str, bool]:
        return {"reached": True}

    client = TestClient(app)

    assert client.get("/added-later").status_code == 401
    assert client.post("/queued/echo").status_code == 401
    assert client.get("/no-such-route").status_code == 401
    assert client.get("/openapi.json").status_code == 401


def test_only_the_public_paths_skip_the_access_check(runtime: Runtime) -> None:
    app = create_app(runtime_factory=lambda: runtime, access_check=_deny_everything)

    assert frozenset({"/health", "/auth/status", "/auth/sign-in", "/setup/admin"}) == PUBLIC_PATHS
    assert PUBLIC_PREFIXES == ("/setup/tokens/",)
    assert TestClient(app).get("/health").status_code == 200
    assert TestClient(app).get("/setup/tokens/unknown").status_code == 404
    assert TestClient(app).get("/setup/tokens").status_code == 401
    assert TestClient(app).get("/health/").status_code == 401


def test_an_access_check_that_allows_lets_the_request_through(runtime: Runtime) -> None:
    seen: list[str] = []

    async def allow(request: Request) -> Response | None:
        seen.append(request.url.path)
        return None

    app = create_app(runtime_factory=lambda: runtime, access_check=allow)
    app.include_router(_routes())

    assert Browser(app).post("/queued/echo").status_code == 200
    assert seen == ["/queued/echo"]


# ---------------------------------------------------------------- transactions


def test_a_successful_request_is_committed_before_the_next_one_reads(client: Browser) -> None:
    job_id = client.post("/queued/echo").json()["id"]

    assert client.get(f"/queued/{job_id}").json() == {"kind": "echo"}


def test_a_failed_request_is_rolled_back(client: Browser, runtime: Runtime) -> None:
    response = client.post("/queued/refused")

    assert response.status_code == 404
    with runtime.read_transaction() as session:
        assert session.execute(text("SELECT count(*) FROM jobs")).scalar() == 0


def test_a_commit_that_fails_is_an_error_response_not_a_success(
    client: Browser, runtime: Runtime
) -> None:
    def refuse(_connection: object) -> None:
        raise OperationalError("COMMIT", {}, Exception("database is locked"))

    event.listen(runtime.engine, "commit", refuse)
    try:
        response = client.post("/queued/echo")
    finally:
        event.remove(runtime.engine, "commit", refuse)

    assert response.status_code == 503
    with runtime.read_transaction() as session:
        assert session.execute(text("SELECT count(*) FROM jobs")).scalar() == 0


def test_a_read_session_does_not_wait_on_a_writer(client: Browser, runtime: Runtime) -> None:
    job_id = client.post("/queued/echo").json()["id"]

    with runtime.transaction() as writer:
        JobQueue(writer).enqueue(kind="held-open")
        response = client.get(f"/queued/{job_id}")

    assert response.json() == {"kind": "echo"}


def test_the_runtime_reaches_a_route(client: Browser) -> None:
    assert client.get("/secret-token").json() == {"round_trip": "sk-test"}


# ---------------------------------------------------------------- failures


def test_a_domain_failure_is_rendered_as_the_status_it_earns(client: Browser) -> None:
    response = client.post("/queued/refused")

    assert response.status_code == 404
    assert response.json() == {"detail": "no such thing as refused"}


def test_a_held_database_is_503_with_a_retry_hint(client: Browser) -> None:
    response = client.get("/busy")

    assert response.status_code == 503
    assert response.json() == {"detail": BUSY_DETAIL}
    assert response.headers["Retry-After"] == str(RETRY_AFTER_SECONDS)


def test_any_other_database_error_is_not_dressed_up_as_busy(client: Browser) -> None:
    assert client.get("/broken").status_code == 500


def test_a_database_held_while_the_access_check_runs_is_503_too(runtime: Runtime) -> None:
    async def held(_request: Request) -> Response | None:
        raise OperationalError("UPDATE sessions", {}, Exception("database is locked"))

    application = create_app(runtime_factory=lambda: runtime, access_check=held)

    response = TestClient(application).get("/anything")

    assert (response.status_code, response.json()) == (503, {"detail": BUSY_DETAIL})
    assert response.headers["Retry-After"] == str(RETRY_AFTER_SECONDS)


def test_a_broken_database_in_the_access_check_is_not_dressed_up_as_busy(
    runtime: Runtime,
) -> None:
    async def broken(_request: Request) -> Response | None:
        raise OperationalError("SELECT 1", {}, Exception("no such table: sessions"))

    application = create_app(runtime_factory=lambda: runtime, access_check=broken)

    response = TestClient(application, raise_server_exceptions=False).get("/anything")

    assert response.status_code == 500


def test_the_busy_message_is_a_sentence() -> None:
    assert BUSY_DETAIL[0].isupper() and BUSY_DETAIL.endswith(".")


@pytest.mark.parametrize("path", ["/health", "/busy", "/queued/none", "/no-such-path"])
def test_every_response_forbids_sniffing_and_storing(client: Browser, path: str) -> None:
    response = client.get(path)

    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Cache-Control"] == "no-store"


def test_a_refused_request_carries_the_same_headers(runtime: Runtime) -> None:
    application = create_app(runtime_factory=lambda: runtime, access_check=_deny_everything)

    response = TestClient(application).get("/auth/sessions")

    assert response.status_code == 401
    assert response.headers["X-Content-Type-Options"] == "nosniff"
    assert response.headers["Cache-Control"] == "no-store"


@pytest.mark.parametrize("path", ["/docs", "/redoc", "/openapi.json"])
def test_the_interactive_api_pages_are_not_served(client: Browser, path: str) -> None:
    assert client.get(path).status_code == 404


def test_a_body_declared_larger_than_the_limit_is_413_before_it_is_read(client: Browser) -> None:
    response = client.post(
        "/queued/big", content=b"x" * (MAX_BODY_BYTES + 1), headers={"content-type": "text/plain"}
    )

    assert response.status_code == 413
    assert "too large" in response.json()["detail"]


def test_a_body_that_grows_past_the_limit_without_declaring_it_is_413(client: Browser) -> None:
    def chunks() -> Iterator[bytes]:
        yield b'{"document": "'
        for _ in range(MAX_BODY_BYTES // 65536 + 1):
            yield b"x" * 65536
        yield b'"}'

    response = client.post("/echo", content=chunks(), headers={"content-type": "application/json"})

    assert response.status_code == 413


def test_a_body_under_the_limit_is_read(client: Browser) -> None:
    response = client.post("/echo", json={"document": "x" * 1024})

    assert (response.status_code, response.json()) == (200, {"size": 1024})


def test_a_unique_conflict_nobody_foresaw_is_409_not_500(client: Browser) -> None:
    response = client.post("/duplicate")

    assert response.status_code == 409
    assert "try again" in response.json()["detail"]


def test_any_other_integrity_error_is_still_a_failure(client: Browser) -> None:
    assert client.post("/orphan").status_code == 500


def test_the_version_is_the_installed_packages() -> None:
    assert importlib.metadata.version("groundscribe") == VERSION
