"""One application for the whole installation: the API under /api, the web app, the worker."""

from __future__ import annotations

import asyncio
import sqlite3
import threading
from pathlib import Path

import httpx
import httpx2
import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from starlette.applications import Starlette

from account_helpers import (
    ADMIN_PASSWORD,
    NEW_INSTALLATION,
    Browser,
    ClientResponse,
    make_runtime,
    set_cookies,
)
from groundscribe.api.access import require_session
from groundscribe.api.app import create_app
from groundscribe.api.csrf import CSRF_COOKIE, CSRF_HEADER
from groundscribe.api.session_cookie import SESSION_COOKIE
from groundscribe.api.site import CONTENT_SECURITY_POLICY, IMMUTABLE, create_site
from groundscribe.app.runtime import Runtime
from groundscribe.db import Base, TransactionFactory, create_engine
from groundscribe.jobs.enums import JobStatus
from groundscribe.jobs.models import Job
from groundscribe.jobs.queue import JobQueue
from groundscribe.jobs.worker import JobContext, JobHandler, JobOutcome, Worker
from mcp_helpers import make_key

PAGE = "<!doctype html><title>GroundScribe</title><div id=root></div>"
SCRIPT = "console.log('app')"
ORIGIN = "http://testserver"


@pytest.fixture
def web_root(tmp_path: Path) -> Path:
    """A built web app: the page, one hashed file, one file beside the page."""
    root = tmp_path / "web"
    (root / "assets").mkdir(parents=True)
    (root / "index.html").write_text(PAGE, encoding="utf-8")
    (root / "assets" / "index-abc123.js").write_text(SCRIPT, encoding="utf-8")
    (root / "robots.txt").write_text("User-agent: *\n", encoding="utf-8")
    # Beside the build, where no request may reach.
    (tmp_path / "secret.txt").write_text("outside the build", encoding="utf-8")
    return root


@pytest.fixture
def site(app: FastAPI, web_root: Path) -> Starlette:
    return create_site(app, web_root=web_root)


@pytest.fixture
def client(site: Starlette) -> TestClient:
    return TestClient(site, base_url=ORIGIN)


def _create_admin(client: TestClient) -> ClientResponse:
    """First-run setup the way the web app does it: token from a read, then the write."""
    client.get("/api/auth/status")
    created: ClientResponse = client.post(
        "/api/setup/admin",
        json={"display_name": "Admin", "login": "admin", "password": ADMIN_PASSWORD},
        headers={CSRF_HEADER: client.cookies[CSRF_COOKIE], "Origin": ORIGIN},
    )
    return created


# ---------------------------------------------------------------- the web app


@pytest.mark.parametrize(
    "path", ["/", "/setup", "/setup/a-one-time-token", "/projects/abc/editor", "/sign-in"]
)
def test_any_page_path_answers_with_the_page_so_a_reload_keeps_its_route(
    client: TestClient, path: str
) -> None:
    response = client.get(path)

    assert response.status_code == 200
    assert response.text == PAGE
    assert response.headers["content-type"].startswith("text/html")


def test_the_page_is_revalidated_and_carries_the_security_headers(client: TestClient) -> None:
    headers = client.get("/projects").headers

    assert headers["cache-control"] == "no-cache"
    assert headers["content-security-policy"] == CONTENT_SECURITY_POLICY
    assert headers["x-content-type-options"] == "nosniff"
    assert headers["referrer-policy"] == "same-origin"


def test_the_policy_allows_only_this_origin_and_no_inline_script() -> None:
    directives = dict(directive.split(" ", 1) for directive in CONTENT_SECURITY_POLICY.split("; "))

    assert directives["default-src"] == "'self'"
    assert directives["script-src"] == "'self'"
    assert directives["connect-src"] == "'self'"
    assert directives["frame-ancestors"] == "'none'"
    assert "'self'" in directives["style-src"]
    assert "'self'" in directives["font-src"]
    assert "http" not in CONTENT_SECURITY_POLICY


def test_a_hashed_file_may_be_cached_for_good(client: TestClient) -> None:
    response = client.get("/assets/index-abc123.js")

    assert response.text == SCRIPT
    assert response.headers["cache-control"] == IMMUTABLE
    assert response.headers["x-content-type-options"] == "nosniff"


def test_a_cached_hashed_file_is_not_sent_again(client: TestClient) -> None:
    etag = client.get("/assets/index-abc123.js").headers["etag"]

    again = client.get("/assets/index-abc123.js", headers={"If-None-Match": etag})

    assert again.status_code == 304
    assert again.headers["cache-control"] == IMMUTABLE


def test_a_missing_hashed_file_is_404_not_the_page(client: TestClient) -> None:
    response = client.get("/assets/index-gone.js")

    assert response.status_code == 404
    assert PAGE not in response.text


def test_a_file_beside_the_page_is_served_as_itself(client: TestClient) -> None:
    response = client.get("/robots.txt")

    assert response.text == "User-agent: *\n"
    assert response.headers["cache-control"] == "no-cache"


@pytest.mark.parametrize(
    "path", ["/../secret.txt", "/%2e%2e/secret.txt", "/assets/../../secret.txt"]
)
def test_a_path_cannot_reach_outside_the_build(site: Starlette, path: str) -> None:
    # Sent raw: a client library would tidy the dots away before the server saw them.
    async def ask() -> httpx.Response:
        transport = httpx.ASGITransport(app=site)
        async with httpx.AsyncClient(transport=transport, base_url=ORIGIN) as raw:
            return await raw.send(httpx.Request("GET", httpx.URL(ORIGIN, raw_path=path.encode())))

    response = asyncio.run(ask())

    assert "outside the build" not in response.text


def test_a_page_path_accepts_only_reads(client: TestClient) -> None:
    assert client.post("/projects").status_code == 405


def test_without_a_build_the_api_is_still_served(app: FastAPI) -> None:
    client = TestClient(create_site(app, web_root=None), base_url=ORIGIN)

    assert client.get("/api/auth/status").status_code == 200
    assert client.get("/").status_code == 404


def test_a_build_with_no_hashed_files_still_serves_its_page(app: FastAPI, tmp_path: Path) -> None:
    (tmp_path / "index.html").write_text(PAGE, encoding="utf-8")
    client = TestClient(create_site(app, web_root=tmp_path), base_url=ORIGIN)

    assert client.get("/").text == PAGE


# ---------------------------------------------------------------- the API under /api


def test_health_answers_at_the_root_and_under_the_api(client: TestClient) -> None:
    assert client.get("/health").json() == client.get("/api/health").json()
    assert client.get("/health").json()["status"] == "ok"


def test_public_paths_stay_public_under_the_prefix(client: TestClient) -> None:
    status = client.get("/api/auth/status")

    assert status.json() == NEW_INSTALLATION
    assert "path=/" in set_cookies(status)[CSRF_COOKIE]


@pytest.mark.parametrize("path", ["/api/auth/sessions", "/api/admin/users", "/api/no/such/route"])
def test_a_signed_out_api_call_is_401_json_never_the_page(client: TestClient, path: str) -> None:
    response = client.get(path)

    assert response.status_code == 401
    assert response.json() == {"detail": "Sign in to continue."}


def test_an_unknown_api_path_is_404_json_once_signed_in(client: TestClient) -> None:
    _create_admin(client)

    for path in ("/api/no/such/route", "/api"):
        response = client.get(path)
        assert response.status_code == 404
        assert response.json() == {"detail": "Not Found"}


@pytest.mark.parametrize("path", ["/health", "/api", "/api/health", "/api/auth/status"])
def test_what_the_api_answers_is_never_stored_or_sniffed(client: TestClient, path: str) -> None:
    response = client.get(path)

    assert response.headers["Cache-Control"] == "no-store"
    assert response.headers["X-Content-Type-Options"] == "nosniff"


def test_setup_and_the_session_work_through_the_prefix(client: TestClient) -> None:
    created = _create_admin(client)

    assert created.status_code == 201, created.text
    # Path=/ so the browser sends the session to /api whatever page it is on.
    assert "path=/" in set_cookies(created)[SESSION_COOKIE]
    assert client.get("/api/auth/status").json()["user"]["login"] == "admin"
    assert client.get("/api/auth/sessions").status_code == 200


def test_a_write_under_the_prefix_is_still_checked_for_forgery(client: TestClient) -> None:
    client.get("/api/auth/status")
    body = {"display_name": "Admin", "login": "admin", "password": ADMIN_PASSWORD}
    token = client.cookies[CSRF_COOKIE]

    no_token = client.post("/api/setup/admin", json=body)
    elsewhere = client.post(
        "/api/setup/admin",
        json=body,
        headers={CSRF_HEADER: token, "Origin": "https://elsewhere.example.com"},
    )

    assert (no_token.status_code, elsewhere.status_code) == (403, 403)
    assert client.get("/api/auth/status").json()["setup_required"] is True


def test_a_signed_out_page_request_gets_the_page_and_no_session(client: TestClient) -> None:
    response = client.get("/admin/accounts")

    assert response.text == PAGE
    assert "set-cookie" not in response.headers


# ---------------------------------------------------------------- the worker


def _worker(transaction: TransactionFactory, handlers: dict[str, JobHandler]) -> Worker:
    return Worker(transaction=transaction, handlers=handlers, worker_id="serve")


def _enqueue(runtime: Runtime, kind: str) -> str:
    with runtime.transaction() as session:
        return JobQueue(session).enqueue(kind=kind).id


def _status(runtime: Runtime, job_id: str) -> JobStatus:
    with runtime.read_transaction() as session:
        return session.get_one(Job, job_id).status


async def _get(site: Starlette, path: str) -> httpx.Response:
    transport = httpx.ASGITransport(app=site)
    async with httpx.AsyncClient(transport=transport, base_url=ORIGIN) as http:
        return await http.get(path)


async def test_the_worker_runs_jobs_while_the_site_is_up_and_stops_with_it(
    app: FastAPI, runtime: Runtime
) -> None:
    ran = threading.Event()

    async def handler(_context: JobContext) -> JobOutcome:
        ran.set()
        return JobOutcome()

    site = create_site(app, web_root=None, worker=_worker(runtime.transaction, {"quick": handler}))
    job_id = _enqueue(runtime, "quick")

    async with site.router.lifespan_context(site):
        assert await asyncio.to_thread(ran.wait, 5)

    assert _status(runtime, job_id) is JobStatus.SUCCEEDED


async def test_a_request_is_answered_while_a_job_is_waiting(app: FastAPI, runtime: Runtime) -> None:
    waiting = threading.Event()
    answer = threading.Event()

    async def slow(_context: JobContext) -> JobOutcome:
        waiting.set()
        await asyncio.to_thread(answer.wait, 5)
        return JobOutcome()

    site = create_site(app, web_root=None, worker=_worker(runtime.transaction, {"slow": slow}))
    job_id = _enqueue(runtime, "slow")

    async with site.router.lifespan_context(site):
        assert await asyncio.to_thread(waiting.wait, 5)

        read = await asyncio.wait_for(_get(site, "/api/auth/status"), timeout=5)

        assert read.json() == NEW_INSTALLATION
        assert _status(runtime, job_id) is JobStatus.RUNNING
        answer.set()

    assert _status(runtime, job_id) is JobStatus.SUCCEEDED


async def test_shutdown_lets_the_job_in_hand_finish(app: FastAPI, runtime: Runtime) -> None:
    started = threading.Event()

    async def brief(_context: JobContext) -> JobOutcome:
        started.set()
        await asyncio.sleep(0.05)
        return JobOutcome()

    site = create_site(app, web_root=None, worker=_worker(runtime.transaction, {"brief": brief}))
    job_id = _enqueue(runtime, "brief")

    async with site.router.lifespan_context(site):
        assert await asyncio.to_thread(started.wait, 5)

    assert _status(runtime, job_id) is JobStatus.SUCCEEDED


async def test_shutdown_hands_back_a_job_that_outlasts_the_grace_period(
    app: FastAPI, runtime: Runtime
) -> None:
    started = threading.Event()

    async def endless(_context: JobContext) -> JobOutcome:
        started.set()
        await asyncio.Event().wait()
        return JobOutcome()

    site = create_site(
        app,
        web_root=None,
        worker=_worker(runtime.transaction, {"endless": endless}),
        worker_grace_seconds=0.05,
    )
    job_id = _enqueue(runtime, "endless")

    async with site.router.lifespan_context(site):
        assert await asyncio.to_thread(started.wait, 5)

    assert _status(runtime, job_id) is JobStatus.PENDING


async def test_without_a_worker_no_job_runs(app: FastAPI, runtime: Runtime) -> None:
    site = create_site(app, web_root=None)
    job_id = _enqueue(runtime, "anything")

    async with site.router.lifespan_context(site):
        await _get(site, "/health")

    assert _status(runtime, job_id) is JobStatus.PENDING


async def _longest_stall(seconds: float) -> float:
    """The longest the event loop went without running this coroutine."""
    loop = asyncio.get_running_loop()
    end = loop.time() + seconds
    longest, last = 0.0, loop.time()
    while last < end:
        await asyncio.sleep(0.01)
        now = loop.time()
        longest, last = max(longest, now - last), now
    return longest


async def test_requests_are_answered_while_the_worker_waits_for_a_locked_database(
    tmp_path: Path,
) -> None:
    database = tmp_path / "locked.db"
    engine = create_engine(f"sqlite+pysqlite:///{database}")
    Base.metadata.create_all(engine)
    runtime = make_runtime(engine, tmp_path)
    app = create_app(runtime_factory=lambda: runtime, access_check=require_session)
    worker = Worker(transaction=runtime.transaction, handlers={}, worker_id="serve")
    site = create_site(app, web_root=None, worker=worker)
    writer = sqlite3.connect(database, isolation_level=None)
    writer.execute("BEGIN IMMEDIATE")
    try:
        async with site.router.lifespan_context(site):
            stall = await _longest_stall(0.5)
            read = await asyncio.wait_for(_get(site, "/api/auth/status"), timeout=2)
            writer.execute("ROLLBACK")
    finally:
        writer.close()
        engine.dispose()

    assert stall < 0.25
    assert read.status_code == 200


# ---------------------------------------------------------------- /mcp


MCP_LIST = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}
MCP_HEADERS = {"Accept": "application/json, text/event-stream"}


async def test_the_site_serves_mcp_at_its_own_path_and_runs_the_server_with_the_site(
    app: FastAPI, writer: Browser, web_root: Path
) -> None:
    key = make_key(writer)
    site = create_site(app, web_root=web_root)
    headers = {**MCP_HEADERS, "Authorization": f"Bearer {key}"}

    async with (
        site.router.lifespan_context(site),
        httpx2.AsyncClient(transport=httpx2.ASGITransport(app=site), base_url=ORIGIN) as http,
    ):
        listed = await http.post("/mcp", json=MCP_LIST, headers=headers)
        uploaded = await http.post(
            "/mcp/uploads", files={"file": ("notes.md", b"Six passed.")}, headers=headers
        )
        refused = await http.post("/mcp", json=MCP_LIST, headers=MCP_HEADERS)
        page = await http.get("/mcp/elsewhere", headers=headers)
        wrong_method = await http.get("/mcp", headers=headers)

    assert listed.status_code == 200
    assert [tool["name"] for tool in listed.json()["result"]["tools"]][:1] == ["list_projects"]
    assert uploaded.status_code == 201
    assert refused.status_code == 401 and refused.headers["www-authenticate"] == "Bearer"
    # Below /mcp is the API's to answer, never the web app's page.
    assert page.status_code == 404 and page.headers["content-type"] == "application/json"
    assert wrong_method.status_code == 405


async def test_the_site_answers_mcp_without_a_redirect_to_a_slash(
    app: FastAPI, writer: Browser
) -> None:
    key = make_key(writer)
    site = create_site(app, web_root=None)

    async with (
        site.router.lifespan_context(site),
        httpx2.AsyncClient(
            transport=httpx2.ASGITransport(app=site), base_url=ORIGIN, follow_redirects=False
        ) as http,
    ):
        answered = await http.post(
            "/mcp", json=MCP_LIST, headers={**MCP_HEADERS, "Authorization": f"Bearer {key}"}
        )

    assert answered.status_code == 200


async def test_the_page_does_not_answer_for_mcp_and_a_key_opens_no_api_route(
    app: FastAPI, writer: Browser, web_root: Path
) -> None:
    key = make_key(writer)
    site = create_site(app, web_root=web_root)

    async with (
        site.router.lifespan_context(site),
        httpx2.AsyncClient(transport=httpx2.ASGITransport(app=site), base_url=ORIGIN) as http,
    ):
        through_api = await http.get("/api/projects", headers={"Authorization": f"Bearer {key}"})

    assert through_api.status_code == 401


@pytest.mark.parametrize("path", ["/api/mcp", "/api/mcp/", "/api/mcp/uploads", "/api/mcp/anything"])
@pytest.mark.parametrize("method", ["GET", "POST"])
async def test_mcp_has_one_address_and_the_api_prefix_does_not_serve_it_again(
    app: FastAPI, writer: Browser, web_root: Path, method: str, path: str
) -> None:
    key = make_key(writer)
    site = create_site(app, web_root=web_root)

    async with (
        site.router.lifespan_context(site),
        httpx2.AsyncClient(transport=httpx2.ASGITransport(app=site), base_url=ORIGIN) as http,
    ):
        answered = await http.request(
            method,
            path,
            headers={**MCP_HEADERS, "Authorization": f"Bearer {key}"},
            content=b"{}",
        )

    assert answered.status_code == 404
    assert answered.json() == {"detail": "Not Found"}
