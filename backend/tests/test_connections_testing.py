"""Testing a connection: what runs, what is kept, and what it never holds."""

from __future__ import annotations

import asyncio
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
from sqlalchemy import Engine, create_engine, select

from account_helpers import Browser, SteppedClock, add_user
from connection_helpers import (
    BASE_URL,
    KEY,
    KEY_UNREADABLE,
    MODEL,
    Clients,
    connection,
    lose_the_keys,
    probed,
    refusing,
    run_test,
    saved,
    working_endpoint,
)
from groundscribe.app.runtime import Runtime
from groundscribe.connections import testing
from groundscribe.connections.errors import AlreadyTesting
from groundscribe.connections.models import ConnectionTest
from groundscribe.connections.settings_form import Endpoint
from groundscribe.connections.testing import run_connection_test
from groundscribe.llm.factory import ApiType, build_client
from groundscribe.llm.protocol import LLMClient
from job_helpers import transactions

REPORT_FIELDS = {
    "model",
    "checks",
    "usable",
    "structured_output_mode",
    "structured_output_attempts",
    "streaming",
    "notes",
    "model_calls",
    "total_ms",
}

ENDPOINT = Endpoint(ApiType.OPENAI_COMPATIBLE, BASE_URL, MODEL, KEY)


def _rows(runtime: Runtime) -> list[ConnectionTest]:
    with runtime.read_transaction() as session:
        return list(session.scalars(select(ConnectionTest)))


@pytest.fixture(autouse=True)
def nobody_is_testing() -> Iterator[None]:
    yield
    testing._testing.clear()


# ---------------------------------------------------------------- a test that works


def test_a_working_endpoint_is_reported_usable_and_the_result_is_kept(
    writer: Browser, runtime: Runtime, clients: Clients
) -> None:
    response = run_test(writer)

    assert response.status_code == 200
    body = response.json()
    assert set(body) == {"test_id", "report", "model_ids"}
    report = body["report"]
    assert set(report) == REPORT_FIELDS
    assert report["usable"] is True
    assert report["structured_output_mode"] == "native_schema"
    assert [check["name"] for check in report["checks"]] == [
        "reachable",
        "completion",
        "structured_output",
        "streaming",
        "model_list",
    ]
    assert {check["status"] for check in report["checks"]} == {"works"}
    assert set(report["checks"][0]) == {"name", "status", "detail", "needed_for", "duration_ms"}
    (row,) = _rows(runtime)
    assert row.id == body["test_id"]
    assert row.report == report


def test_the_endpoint_is_reached_with_exactly_what_was_typed(
    writer: Browser, clients: Clients
) -> None:
    probed(writer, name="Not needed", base_url=f"{BASE_URL}/", model=f" {MODEL} ")

    (built,) = clients.built
    assert (built.api_type, built.base_url, built.model, built.api_key) == (
        ApiType.OPENAI_COMPATIBLE,
        BASE_URL,
        MODEL,
        KEY,
    )
    assert {request.headers["authorization"] for request in clients.requests} == {f"Bearer {KEY}"}


def test_the_model_list_is_returned_for_the_form_and_not_stored(
    writer: Browser, runtime: Runtime, clients: Clients
) -> None:
    body = probed(writer)

    assert body["model_ids"] == [MODEL, "other-model"]
    assert "model_ids" not in body["report"]
    assert "other-model" not in str(_rows(runtime)[0].report)


def test_an_endpoint_that_fails_is_a_finding_and_not_an_error(
    writer: Browser, runtime: Runtime, clients: Clients
) -> None:
    clients.handler = refusing(401, "Invalid key")

    body = probed(writer)

    assert body["report"]["usable"] is False
    reachable = body["report"]["checks"][0]
    assert (reachable["name"], reachable["status"]) == ("reachable", "failed")
    assert "rejected the API key" in reachable["detail"]
    assert len(_rows(runtime)) == 1


def test_testing_changes_no_connection(writer: Browser, clients: Clients) -> None:
    saved(writer, name="Mine")

    probed(writer, name="Other", model="other-model")

    found = connection(writer)
    assert found is not None
    assert (found["name"], found["model"], found["test_report"]) == ("Mine", MODEL, None)


# ---------------------------------------------------------------- the key


def test_a_saved_connection_is_tested_with_its_stored_key_when_asked(
    writer: Browser, clients: Clients
) -> None:
    saved(writer)

    probed(writer, api_key=None, keep_api_key=True)

    assert clients.built[0].api_key == KEY
    assert {request.headers["authorization"] for request in clients.requests} == {f"Bearer {KEY}"}


def test_a_key_typed_in_the_form_is_the_one_tested_even_when_keeping_is_asked(
    writer: Browser, clients: Clients
) -> None:
    saved(writer)

    probed(writer, api_key="sk-test-typed", keep_api_key=True)

    assert clients.built[0].api_key == "sk-test-typed"


def test_keeping_a_key_that_was_never_saved_is_refused_with_409_and_calls_nothing(
    writer: Browser, runtime: Runtime, clients: Clients
) -> None:
    response = run_test(writer, api_key=None, keep_api_key=True)

    assert response.status_code == 409
    assert "no saved connection" in response.json()["detail"]
    assert clients.built == []
    assert _rows(runtime) == []


def test_keeping_a_key_this_server_can_no_longer_read_is_refused_with_409_and_calls_nothing(
    writer: Browser, runtime: Runtime, clients: Clients, tmp_path: Path
) -> None:
    saved(writer)
    lose_the_keys(runtime, tmp_path)

    response = run_test(writer, api_key=None, keep_api_key=True)

    assert response.status_code == 409
    assert response.json() == {"detail": KEY_UNREADABLE}
    assert clients.built == []


def test_an_endpoint_that_needs_no_key_is_tested_without_one(
    writer: Browser, clients: Clients
) -> None:
    probed(writer, api_key=None)

    assert clients.built[0].api_key is None
    assert all("authorization" not in request.headers for request in clients.requests)


# ---------------------------------------------------------------- refusing before any call


@pytest.mark.parametrize(
    ("overrides", "field"),
    [
        ({"name": ""}, "name"),
        ({"api_type": "gemini"}, "api_type"),
        ({"base_url": "ftp://api.example.com"}, "base_url"),
        ({"api_key": "two\nlines"}, "api_key"),
        ({"model": ""}, "model"),
    ],
)
def test_a_form_that_cannot_be_used_is_refused_with_its_field_and_calls_nothing(
    writer: Browser, runtime: Runtime, clients: Clients, overrides: dict[str, str], field: str
) -> None:
    response = run_test(writer, **overrides)

    assert response.status_code == 422
    assert response.json()["field"] == field
    assert clients.built == []
    assert _rows(runtime) == []


def test_a_refused_form_does_not_count_towards_the_limit(writer: Browser, clients: Clients) -> None:
    for _ in range(10):
        assert run_test(writer, model="").status_code == 422

    assert run_test(writer).status_code == 200


# ---------------------------------------------------------------- the rate limit


def test_the_seventh_test_in_a_minute_is_refused_with_429_and_when_to_come_back(
    writer: Browser, clients: Clients, clock: SteppedClock
) -> None:
    for _ in range(6):
        probed(writer)
    built = len(clients.built)

    refused = run_test(writer)

    assert refused.status_code == 429
    assert refused.json() == {
        "detail": "Too many tests in a short time. Wait a moment and try again."
    }
    assert refused.headers["retry-after"] == "60"
    assert len(clients.built) == built

    clock.advance(seconds=59)
    assert run_test(writer).headers["retry-after"] == "1"

    clock.advance(seconds=1)
    assert run_test(writer).status_code == 200


def test_the_limit_is_each_users_own(writer: Browser, writer2: Browser, clients: Clients) -> None:
    for _ in range(6):
        probed(writer)

    assert run_test(writer).status_code == 429
    assert run_test(writer2).status_code == 200


# ---------------------------------------------------------------- one at a time


def test_a_second_test_while_one_runs_is_refused_with_409(
    writer: Browser, clients: Clients, monkeypatch: pytest.MonkeyPatch
) -> None:
    user = writer.user()
    assert user is not None
    monkeypatch.setattr(testing, "_testing", {user["id"]})

    response = run_test(writer)

    assert response.status_code == 409
    assert response.json() == {"detail": "A test is already running."}
    assert clients.built == []


async def test_a_test_that_is_running_blocks_that_users_next_one_until_it_ends(
    runtime: Runtime,
) -> None:
    with runtime.transaction() as session:
        add_user(session, "writer")
        add_user(session, "writer2")
    opened = asyncio.Event()
    release = asyncio.Event()

    async def hold(request: httpx.Request) -> httpx.Response:
        opened.set()
        await release.wait()
        return working_endpoint(request)

    def build(api_type: ApiType, *, base_url: str, model: str, api_key: str | None) -> LLMClient:
        return build_client(
            api_type,
            base_url=base_url,
            model=model,
            api_key=api_key,
            transport=httpx.MockTransport(hold),
        )

    first = asyncio.create_task(
        run_connection_test(runtime, "writer", ENDPOINT, keep_api_key=False, build=build)
    )
    await asyncio.wait_for(opened.wait(), timeout=10)

    with pytest.raises(AlreadyTesting):
        await run_connection_test(runtime, "writer", ENDPOINT, keep_api_key=False, build=build)
    other = asyncio.create_task(
        run_connection_test(runtime, "writer2", ENDPOINT, keep_api_key=False, build=build)
    )
    release.set()
    done = await asyncio.wait_for(asyncio.gather(first, other), timeout=10)
    again = await run_connection_test(runtime, "writer", ENDPOINT, keep_api_key=False, build=build)

    assert [run.report.usable for run in (*done, again)] == [True, True, True]


async def test_a_test_that_dies_does_not_leave_the_user_locked_out(runtime: Runtime) -> None:
    with runtime.transaction() as session:
        add_user(session, "writer")

    def explode(api_type: ApiType, *, base_url: str, model: str, api_key: str | None) -> LLMClient:
        raise RuntimeError("the builder fell over")

    with pytest.raises(RuntimeError):
        await run_connection_test(runtime, "writer", ENDPOINT, keep_api_key=False, build=explode)

    assert testing._testing == set()


# ---------------------------------------------------------------- no transaction while it runs


async def test_no_transaction_is_held_while_the_endpoint_is_being_called(
    runtime: Runtime, file_engine: Engine, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A test can take a minute. While the endpoint is called, a second connection writes.

    Were the test holding a transaction across the call, that write would wait
    out the busy timeout and fail.
    """
    monkeypatch.setattr("groundscribe.db.BUSY_TIMEOUT_MS", 500)
    with runtime.transaction() as session:
        add_user(session, "writer")
    other_process = create_engine(file_engine.url.render_as_string(hide_password=False))
    written: list[str] = []

    def write_while_the_endpoint_answers(request: httpx.Request) -> httpx.Response:
        if not written:
            with transactions(other_process)() as session:
                written.append(add_user(session, "intruder").id)
        return working_endpoint(request)

    def build(api_type: ApiType, *, base_url: str, model: str, api_key: str | None) -> LLMClient:
        return build_client(
            api_type,
            base_url=base_url,
            model=model,
            api_key=api_key,
            transport=httpx.MockTransport(write_while_the_endpoint_answers),
        )

    run = await asyncio.wait_for(
        run_connection_test(runtime, "writer", ENDPOINT, keep_api_key=False, build=build),
        timeout=20,
    )
    other_process.dispose()

    assert written == ["intruder"]
    assert run.report.usable is True
    assert [row.id for row in _rows(runtime)] == [run.test_id]


# ---------------------------------------------------------------- rows are bounded


def test_each_test_leaves_one_row_and_old_ones_go(
    writer: Browser, runtime: Runtime, clients: Clients, clock: SteppedClock
) -> None:
    probed(writer)
    probed(writer)
    assert len(_rows(runtime)) == 2

    clock.advance(hours=2)
    last = probed(writer)

    assert [row.id for row in _rows(runtime)] == [last["test_id"]]
