"""The application shell: health, the guard, status mapping, and request transactions."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi import APIRouter, FastAPI, Request, Response
from fastapi.responses import JSONResponse
from fastapi.testclient import TestClient
from sqlalchemy import event, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError

from groundscribe.api.app import (
    BUSY_DETAIL,
    PUBLIC_PATHS,
    RETRY_AFTER_SECONDS,
    VERSION,
    create_app,
    register_domain_errors,
)
from groundscribe.api.deps import ReadSessionDep, RuntimeDep, SessionDep
from groundscribe.app.runtime import Runtime
from groundscribe.jobs.models import Job
from groundscribe.jobs.queue import JobQueue
from groundscribe.privacy.encryption import SECRETS_KEY_NAME, KeyFileStore, SecretBox
from groundscribe.prompts import PromptStore
from groundscribe.storage.blob_store import BlobStore


class NotThere(Exception):
    """A stand-in domain failure."""


@pytest.fixture
def runtime(file_engine: Engine, tmp_path: Path) -> Runtime:
    return Runtime(
        engine=file_engine,
        blobs=BlobStore(tmp_path / "blobs"),
        prompts=PromptStore(tmp_path / "prompts"),
        secrets=SecretBox(KeyFileStore(tmp_path / "keys", name=SECRETS_KEY_NAME)),
    )


def _routes() -> APIRouter:
    """Routes that exercise the request-scoped dependencies."""
    router = APIRouter()

    @router.post("/jobs/{kind}")
    def enqueue(kind: str, session: SessionDep) -> dict[str, str]:
        job = JobQueue(session).enqueue(kind=kind)
        if kind == "refused":
            raise NotThere(f"no such thing as {kind}")
        return {"id": job.id}

    @router.get("/jobs/{job_id}")
    def read(job_id: str, session: ReadSessionDep) -> dict[str, str | None]:
        job = session.get(Job, job_id)
        return {"kind": job.kind if job is not None else None}

    @router.get("/busy")
    def busy() -> None:
        raise OperationalError("UPDATE jobs", {}, Exception("database is locked"))

    @router.get("/broken")
    def broken() -> None:
        raise OperationalError("SELECT 1", {}, Exception("no such table: jobs"))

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
def client(app: FastAPI) -> Iterator[TestClient]:
    with TestClient(app, raise_server_exceptions=False) as test_client:
        yield test_client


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


def test_without_an_access_check_the_application_is_open(client: TestClient) -> None:
    assert client.post("/jobs/echo").status_code == 200


def test_every_route_is_behind_the_access_check_by_default(runtime: Runtime) -> None:
    app = create_app(runtime_factory=lambda: runtime, access_check=_deny_everything)
    app.include_router(_routes())

    @app.get("/added-later")
    def added_later() -> dict[str, bool]:
        return {"reached": True}

    client = TestClient(app)

    assert client.get("/added-later").status_code == 401
    assert client.post("/jobs/echo").status_code == 401
    assert client.get("/no-such-route").status_code == 401
    assert client.get("/openapi.json").status_code == 401


def test_only_the_public_paths_skip_the_access_check(runtime: Runtime) -> None:
    app = create_app(runtime_factory=lambda: runtime, access_check=_deny_everything)

    assert frozenset({"/health"}) == PUBLIC_PATHS
    assert TestClient(app).get("/health").status_code == 200
    assert TestClient(app).get("/health/").status_code == 401


def test_an_access_check_that_allows_lets_the_request_through(runtime: Runtime) -> None:
    seen: list[str] = []

    async def allow(request: Request) -> Response | None:
        seen.append(request.url.path)
        return None

    app = create_app(runtime_factory=lambda: runtime, access_check=allow)
    app.include_router(_routes())

    assert TestClient(app).post("/jobs/echo").status_code == 200
    assert seen == ["/jobs/echo"]


# ---------------------------------------------------------------- transactions


def test_a_successful_request_is_committed_before_the_next_one_reads(client: TestClient) -> None:
    job_id = client.post("/jobs/echo").json()["id"]

    assert client.get(f"/jobs/{job_id}").json() == {"kind": "echo"}


def test_a_failed_request_is_rolled_back(client: TestClient, runtime: Runtime) -> None:
    response = client.post("/jobs/refused")

    assert response.status_code == 404
    with runtime.read_transaction() as session:
        assert session.execute(text("SELECT count(*) FROM jobs")).scalar() == 0


def test_a_commit_that_fails_is_an_error_response_not_a_success(
    client: TestClient, runtime: Runtime
) -> None:
    def refuse(_connection: object) -> None:
        raise OperationalError("COMMIT", {}, Exception("database is locked"))

    event.listen(runtime.engine, "commit", refuse)
    try:
        response = client.post("/jobs/echo")
    finally:
        event.remove(runtime.engine, "commit", refuse)

    assert response.status_code == 503
    with runtime.read_transaction() as session:
        assert session.execute(text("SELECT count(*) FROM jobs")).scalar() == 0


def test_a_read_session_does_not_wait_on_a_writer(client: TestClient, runtime: Runtime) -> None:
    job_id = client.post("/jobs/echo").json()["id"]

    with runtime.transaction() as writer:
        JobQueue(writer).enqueue(kind="held-open")
        response = client.get(f"/jobs/{job_id}")

    assert response.json() == {"kind": "echo"}


def test_the_runtime_reaches_a_route(client: TestClient) -> None:
    assert client.get("/secret-token").json() == {"round_trip": "sk-test"}


# ---------------------------------------------------------------- failures


def test_a_domain_failure_is_rendered_as_the_status_it_earns(client: TestClient) -> None:
    response = client.post("/jobs/refused")

    assert response.status_code == 404
    assert response.json() == {"detail": "no such thing as refused"}


def test_a_held_database_is_503_with_a_retry_hint(client: TestClient) -> None:
    response = client.get("/busy")

    assert response.status_code == 503
    assert response.json() == {"detail": BUSY_DETAIL}
    assert response.headers["Retry-After"] == str(RETRY_AFTER_SECONDS)


def test_any_other_database_error_is_not_dressed_up_as_busy(client: TestClient) -> None:
    assert client.get("/broken").status_code == 500
