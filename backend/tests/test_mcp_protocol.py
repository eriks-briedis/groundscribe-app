"""The wiring, proven with the protocol's own client: connect, list the tools, call them.

Both ways a client may start are driven: the handshake of earlier revisions of the
protocol, and the later one where each request carries what the server needs to
know. The key is sent in a header, as every client sends it.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

import httpx2
import pytest
from fastapi import FastAPI
from mcp import Client, MCPError
from mcp.client.streamable_http import streamable_http_client

from account_helpers import Browser
from groundscribe import __version__
from groundscribe.api.access import require_session
from groundscribe.api.app import create_app
from groundscribe.api.key_access import require_access_key
from groundscribe.app.runtime import Runtime
from groundscribe.mcp_server.descriptions import INSTRUCTIONS
from groundscribe.mcp_server.server import NOT_RUNNING
from mcp_helpers import make_key
from source_helpers import extraction_worker

NOTES = "# Run\n\nSuite: retrieval-v2. 6 of 10 tests passed.\n"
ORIGIN = "http://testserver"


@asynccontextmanager
async def connected(app: FastAPI, key: str, mode: str) -> AsyncIterator[Client]:
    """A client of the protocol's own, talking to ``app`` the way one talks to a server."""
    async with app.router.lifespan_context(app):
        transport = httpx2.ASGITransport(app=app)
        async with (
            httpx2.AsyncClient(
                transport=transport, base_url=ORIGIN, headers={"Authorization": f"Bearer {key}"}
            ) as http,
            Client(streamable_http_client(f"{ORIGIN}/mcp", http_client=http), mode=mode) as client,
        ):
            yield client


@pytest.mark.parametrize("mode", ["legacy", "auto"])
async def test_a_client_of_the_protocol_lists_the_tools_and_imports_a_source(
    app: FastAPI, writer: Browser, runtime: Runtime, mode: str
) -> None:
    key = make_key(writer)

    async with connected(app, key, mode) as client:
        assert client.server_info is not None
        assert (client.server_info.name, client.server_info.version) == (
            "groundscribe",
            __version__,
        )
        if mode == "legacy":
            assert client.instructions == INSTRUCTIONS
        listed = await client.list_tools()
        assert [tool.name for tool in listed.tools] == [
            "list_projects",
            "create_project",
            "list_sources",
            "get_source",
            "preview_source_import",
            "commit_source_import",
        ]
        assert all(tool.output_schema is not None for tool in listed.tools)

        project = (
            await client.call_tool("create_project", {"title": "Article"})
        ).structured_content
        assert project is not None
        previewed = await client.call_tool(
            "preview_source_import",
            {
                "project_id": project["id"],
                "sources": [{"title": "Eval notes", "content": NOTES, "origin": "docs/n.md"}],
            },
        )
        assert previewed.is_error is False
        assert previewed.structured_content is not None
        assert previewed.structured_content["items"][0]["action"] == "add"
        committed = await client.call_tool(
            "commit_source_import", {"import_id": previewed.structured_content["import_id"]}
        )
        assert committed.structured_content is not None
        assert committed.structured_content["counts"]["added"] == 1

    await extraction_worker(runtime).run_until_idle()
    async with connected(_second_application(runtime), key, mode) as client:
        sources = await client.call_tool("list_sources", {"project_id": project["id"]})
        assert sources.structured_content is not None
        (found,) = sources.structured_content["sources"]
        assert (found["origin"], found["status"]) == ("docs/n.md", "ready")


def _second_application(runtime: Runtime) -> FastAPI:
    """Another application on the same data: a server runs once, so a new run needs a new one."""
    return create_app(
        runtime_factory=lambda: runtime,
        access_check=require_session,
        key_check=require_access_key,
    )


@pytest.mark.parametrize("mode", ["legacy", "auto"])
async def test_a_tool_that_refuses_is_an_error_result_with_a_sentence_and_not_a_protocol_error(
    app: FastAPI, writer: Browser, mode: str
) -> None:
    key = make_key(writer)

    async with connected(app, key, mode) as client:
        refused = await client.call_tool("list_sources", {"project_id": "nope"})

    assert refused.is_error is True
    assert refused.content[0].text.endswith("No project with that id. Call list_projects.")  # type: ignore[union-attr]
    assert refused.structured_content is None


@pytest.mark.parametrize("mode", ["legacy", "auto"])
async def test_a_client_without_a_valid_key_is_not_let_in(app: FastAPI, mode: str) -> None:
    with pytest.raises(BaseExceptionGroup) as refused:
        async with connected(app, "gsk_made-up", mode):
            pass

    assert refused.group_contains(MCPError, match="error response")


async def test_a_client_that_is_refused_is_told_by_the_server_to_send_a_key(
    app: FastAPI,
) -> None:
    async with (
        app.router.lifespan_context(app),
        httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url=ORIGIN) as http,
    ):
        refused = await http.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            headers={"Accept": "application/json, text/event-stream"},
        )

    assert refused.status_code == 401
    assert refused.headers["www-authenticate"] == "Bearer"


async def test_the_server_answers_whatever_host_name_it_is_reached_by(
    app: FastAPI, writer: Browser
) -> None:
    """The SDK's own default would accept only localhost; an installation has any name."""
    key = make_key(writer)
    body = {"jsonrpc": "2.0", "id": 1, "method": "tools/list"}

    async with app.router.lifespan_context(app):
        for host in ("desk.example.com", "192.0.2.7:8000", "localhost:8000"):
            async with httpx2.AsyncClient(
                transport=httpx2.ASGITransport(app=app), base_url=f"http://{host}"
            ) as http:
                answered = await http.post(
                    "/mcp",
                    json=body,
                    headers={
                        "Authorization": f"Bearer {key}",
                        "Accept": "application/json, text/event-stream",
                        "Origin": f"http://{host}",
                    },
                )
                assert answered.status_code == 200, host


async def test_each_application_runs_its_own_server_so_a_second_one_starts(
    runtime: Runtime, writer: Browser
) -> None:
    key = make_key(writer)

    for _ in range(2):
        async with connected(_second_application(runtime), key, "legacy") as client:
            assert (await client.list_tools()).tools


async def test_one_application_cannot_run_its_server_twice(app: FastAPI) -> None:
    async with app.router.lifespan_context(app):
        pass

    with pytest.raises(RuntimeError, match="only be called once"):
        async with app.router.lifespan_context(app):
            pass


def test_building_the_application_leaves_the_root_logger_alone(runtime: Runtime) -> None:
    root = logging.getLogger()
    handlers, level = list(root.handlers), root.level

    _second_application(runtime)

    assert root.handlers == handlers
    assert root.level == level


async def test_a_call_to_the_endpoint_before_the_server_runs_is_told_so_and_not_failed_bare(
    app: FastAPI, writer: Browser
) -> None:
    """Nothing ran the lifespan, as when an application is mounted by one that does not run it."""
    key = make_key(writer)
    async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url=ORIGIN) as http:
        answered = await http.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            headers={"Authorization": f"Bearer {key}", "Accept": "application/json"},
        )

    assert answered.status_code == 503
    assert answered.json() == {"detail": NOT_RUNNING}


async def test_the_endpoint_is_not_running_again_once_the_application_has_stopped(
    app: FastAPI, writer: Browser
) -> None:
    key = make_key(writer)
    async with app.router.lifespan_context(app):
        pass
    async with httpx2.AsyncClient(transport=httpx2.ASGITransport(app=app), base_url=ORIGIN) as http:
        answered = await http.post(
            "/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
            headers={"Authorization": f"Bearer {key}", "Accept": "application/json"},
        )

    assert answered.status_code == 503
