"""Every model call is recorded: each job kind, each adapter, and the connection test.

A trace is only worth reading if nothing that calls a model can leave it out. These
tests run each kind of job that does, and read what it left through the routes a person
uses; and they fail when a module reaches a model by some way that does not record.
"""

from __future__ import annotations

import ast
from collections.abc import Awaitable, Callable
from pathlib import Path

import httpx
import pytest

from account_helpers import Browser
from checking_helpers import answer as check_answer
from checking_helpers import check, nothing_new, started, supports
from claim_helpers import article
from connection_helpers import KEY, VALID, Clients, probed, refusing, saved, working_endpoint
from drafting_helpers import ARTICLE, article_id_of, draft, new_project, say
from drafting_helpers import add_source as add_draft_source
from editing_helpers import FIRST, SECOND, answer, commented, edit, script
from groundscribe.app.bootstrap import JOB_HANDLERS
from groundscribe.app.runtime import Runtime
from groundscribe.checking.request import CHECK_CLAIMS
from groundscribe.drafting.brief import DRAFT_ARTICLE
from groundscribe.editing.request import PROPOSE_EDITS
from groundscribe.jobs.enums import JobStatus
from groundscribe.jobs.models import Job
from groundscribe.provenance.recorder import ProvenanceRecorder
from groundscribe.reviewing.request import REVIEW_ARTICLE
from groundscribe.revising.waiting import REVISE_ARTICLE
from groundscribe.sources.extraction_job import EXTRACT_SOURCE
from review_helpers import article_to_review, run_review
from review_helpers import note as review_note
from review_helpers import say as say_review
from revision_helpers import article_with_notes, revise
from revision_helpers import say as say_revision
from streaming_helpers import StreamingClient
from trace_helpers import listed, read

#: Where a job ran, and the job: a way of running one kind of job to its end.
Ran = tuple[str, str, Job]

#: A way of running one kind of job to its end: the project and the article it ran in, and the job.
Scenario = Callable[[Browser, Runtime, StreamingClient], Awaitable[Ran]]


async def _draft(browser: Browser, runtime: Runtime, client: StreamingClient) -> Ran:
    saved(browser)
    project = new_project(browser)
    await add_draft_source(runtime, browser, project["id"])
    say(client, ARTICLE, size=30)
    job = await draft(runtime, browser, project, pointers="Why the eval failed")
    return project["id"], article_id_of(project), job


async def _check(browser: Browser, runtime: Runtime, client: StreamingClient) -> Ran:
    run = await started(browser, runtime, article())
    nothing_new(client)
    check_answer(client, supports("C1"))
    return run.project_id, run.id, await check(runtime, run, "open")


async def _edit(browser: Browser, runtime: Runtime, client: StreamingClient) -> Ran:
    run = await commented(browser, runtime, None, FIRST, SECOND)
    script(client, answer("6 of 10 tests passed"))
    return run.project_id, run.id, await edit(runtime, run)


async def _revise(browser: Browser, runtime: Runtime, client: StreamingClient) -> Ran:
    run = await article_with_notes(browser, runtime)
    say_revision(client, size=30)
    return run.project_id, run.id, await revise(runtime, run)


async def _review(browser: Browser, runtime: Runtime, client: StreamingClient) -> Ran:
    run = article_to_review(browser, runtime)
    say_review(client, review_note())
    return run.project_id, run.id, await run_review(runtime, run)


#: Each kind of job that calls a model, and a way of running one.
MODEL_JOBS: dict[str, Scenario] = {
    DRAFT_ARTICLE: _draft,
    CHECK_CLAIMS: _check,
    PROPOSE_EDITS: _edit,
    REVISE_ARTICLE: _revise,
    REVIEW_ARTICLE: _review,
}

#: Written text, which has no structure to read back, and so no parsed response.
WRITES_PROSE = {DRAFT_ARTICLE, REVISE_ARTICLE}


def test_every_kind_of_job_is_one_that_calls_a_model_and_is_run_here_or_one_that_does_not() -> None:
    """A new kind of job has to be put in one of the two, which is the point."""
    assert set(JOB_HANDLERS) == set(MODEL_JOBS) | {EXTRACT_SOURCE}


@pytest.mark.parametrize("kind", MODEL_JOBS)
async def test_a_job_that_calls_a_model_leaves_an_operation_found_from_the_job(
    kind: str, writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    project, article_id, job = await MODEL_JOBS[kind](writer, check_runtime, drafter)

    assert job.status is JobStatus.SUCCEEDED
    for page in (listed(writer, project, job_id=job.id), listed(writer, job_id=job.id)):
        (found,) = page["operations"]
        assert (found["kind"], found["job_id"], found["status"]) == (kind, job.id, "succeeded")
        assert (found["project_id"], found["article_id"]) == (project, article_id)
        assert found["call_count"] >= 1 and found["failed_call_count"] == 0
        assert found["completed_at"] is not None and found["error"] is None
    assert [item["job_id"] for item in listed(writer, project)["operations"]] == [job.id]


@pytest.mark.parametrize("kind", MODEL_JOBS)
async def test_every_call_of_a_job_has_its_request_and_its_answer_to_read(
    kind: str, writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    project, _article_id, job = await MODEL_JOBS[kind](writer, check_runtime, drafter)

    (found,) = listed(writer, project, job_id=job.id)["operations"]
    calls = read(writer, found["id"], project_id=project).json()["calls"]

    assert calls
    for call in calls:
        assert call["outcome"] == "accepted" and call["has_request"] and call["has_raw_response"]
        assert call["has_parsed_response"] is (kind not in WRITES_PROSE)
        shown = read(writer, found["id"], call["id"], project_id=project).json()
        request = shown["request"]
        assert request["template_id"] == call["template_id"]
        assert request["template_version"] == call["template_version"]
        assert [message["role"] for message in request["messages"]][-1] == "user"
        assert request["messages"][-1]["content"] == request["rendered_prompt"]
        assert request["redacted"] is True
        assert shown["raw_response"]
        assert (shown["parsed_response"] is not None) is (kind not in WRITES_PROSE)


@pytest.mark.parametrize("kind", MODEL_JOBS)
async def test_a_job_the_endpoint_refuses_leaves_the_call_that_failed_and_how_it_ended(
    kind: str, writer: Browser, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(
        "groundscribe.connections.targets.build_client", Clients(refusing(401, "not allowed"))
    )

    project, _article_id, job = await MODEL_JOBS[kind](writer, check_runtime, StreamingClient())

    assert job.status is JobStatus.FAILED
    (found,) = listed(writer, project, job_id=job.id)["operations"]
    assert (found["kind"], found["status"], found["job_id"]) == (kind, "failed", job.id)
    assert found["error"] and found["failed_call_count"] == found["call_count"] >= 1
    (call, *_) = read(writer, found["id"], project_id=project).json()["calls"]
    assert (call["outcome"], call["has_request"], call["has_raw_response"]) == (
        "provider_error",
        True,
        False,
    )
    assert call["error_message"]
    shown = read(writer, found["id"], call["id"], project_id=project).json()
    assert shown["request"]["messages"] and shown["raw_response"] is None


# ---------------------------------------------------------------- the connection test


@pytest.fixture(autouse=True)
def no_pause_between_tries(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("groundscribe.llm.connection_test.RETRY_PAUSE_SECONDS", 0.0)


def test_a_connection_test_records_each_model_call_it_makes(
    writer: Browser, clients: Clients
) -> None:
    probed(writer)

    (found,) = listed(writer)["operations"]
    assert (
        found["kind"],
        found["status"],
        found["project_id"],
        found["article_id"],
        found["job_id"],
    ) == ("test_connection", "succeeded", None, None, None)
    calls = read(writer, found["id"]).json()["calls"]
    assert [call["template_id"] for call in calls] == [
        "connection_test.completion",
        "connection_test.structured.native_schema",
        "connection_test.streaming",
    ]
    assert found["call_count"] == len(clients.requests) - 1  # the model list is no call to a model
    for call in calls:
        assert (call["outcome"], call["api_type"], call["model"]) == (
            "accepted",
            "openai_compatible",
            "example-model",
        )
        assert call["connection_name"] is None and call["parent_call_id"] is None
        assert call["has_request"] and call["has_raw_response"]
    plain, structured, streamed = (read(writer, found["id"], call["id"]).json() for call in calls)
    assert plain["request"]["messages"] == [
        {"role": "user", "content": "This is a connection test. Reply with the single word: ready"}
    ]
    assert plain["raw_response"] == "ready"
    assert streamed["raw_response"] == "ready"
    assert structured["request"]["output_schema"]["title"] == "ConnectionProbe"
    assert structured["raw_response"] == VALID
    assert KEY not in "".join(response.text for response in writer.history)


def test_a_second_try_of_a_probe_is_recorded_as_the_retry_of_the_first(
    writer: Browser, clients: Clients
) -> None:
    failed: list[httpx.Request] = []

    def overloaded_once(request: httpx.Request) -> httpx.Response:
        if request.method == "POST" and not failed:
            failed.append(request)
            return httpx.Response(503, json={"error": {"message": "overloaded"}})
        return working_endpoint(request)

    clients.handler = overloaded_once

    probed(writer)

    (found,) = listed(writer)["operations"]
    first, second, *_ = read(writer, found["id"]).json()["calls"]
    assert (first["outcome"], first["retry_type"], first["has_raw_response"]) == (
        "provider_error",
        None,
        False,
    )
    assert (second["outcome"], second["retry_type"], second["parent_call_id"]) == (
        "accepted",
        "provider_error",
        first["id"],
    )
    assert second["attempt_ordinal"] == 2
    assert (found["call_count"], found["failed_call_count"]) == (4, 1)


def test_a_connection_test_the_endpoint_refuses_is_recorded_with_the_refused_call(
    writer: Browser, clients: Clients
) -> None:
    clients.handler = refusing(401, "The key is not allowed.")

    probed(writer)

    (found,) = listed(writer)["operations"]
    (call,) = read(writer, found["id"]).json()["calls"]
    assert (found["status"], found["call_count"], found["failed_call_count"]) == ("succeeded", 1, 1)
    assert call["outcome"] == "provider_error" and call["has_request"]
    assert call["error_message"]


@pytest.mark.parametrize(
    "failing", ["start_operation", "record_model_invocation", "finish_operation"]
)
def test_a_trace_that_cannot_be_written_never_costs_the_person_the_result_of_the_test(
    failing: str, writer: Browser, clients: Clients, monkeypatch: pytest.MonkeyPatch
) -> None:
    def broken(*args: object, **kwargs: object) -> None:
        raise RuntimeError("the database is locked")

    monkeypatch.setattr(ProvenanceRecorder, failing, broken)

    tested = probed(writer)

    assert tested["report"]["usable"] is True
    assert tested["test_id"]
    assert saved(writer, test_id=tested["test_id"])["test_report"] is not None


def test_one_user_does_not_see_the_calls_of_anothers_connection_test(
    writer: Browser, writer2: Browser, clients: Clients
) -> None:
    probed(writer)

    assert listed(writer2)["operations"] == []
    assert len(listed(writer)["operations"]) == 1


# ---------------------------------------------------------------- nothing else reaches a model

SOURCE = Path(__file__).resolve().parents[1] / "src" / "groundscribe"

#: Where a client is asked for an answer, and how that is recorded there.
RECORDING = {"llm/generation.py", "llm/connection_test.py"}

#: Where a client is built. The settings form builds one only to see that the address is
#: accepted, and never asks it anything; the rest hand it to code that records.
BUILDING = {
    "api/routes/connections.py",
    "connections/settings_form.py",
    "connections/targets.py",
    "connections/testing.py",
}


def _modules() -> dict[str, ast.Module]:
    return {
        str(path.relative_to(SOURCE)): ast.parse(path.read_text(encoding="utf-8"))
        for path in sorted(SOURCE.rglob("*.py"))
    }


def _asks_a_client(tree: ast.Module) -> bool:
    """Whether the module uses ``complete`` or ``stream`` of something named for a client."""
    return any(
        isinstance(node, ast.Attribute)
        and node.attr in {"complete", "stream"}
        and isinstance(node.value, ast.Attribute | ast.Name)
        and (node.value.attr if isinstance(node.value, ast.Attribute) else node.value.id).endswith(
            "client"
        )
        for node in ast.walk(tree)
    )


def _names(tree: ast.Module) -> set[str]:
    return {
        *(node.id for node in ast.walk(tree) if isinstance(node, ast.Name)),
        *(node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)),
    }


def test_the_only_code_that_asks_a_client_for_an_answer_records_what_it_asks() -> None:
    modules = _modules()

    assert {name for name, tree in modules.items() if _asks_a_client(tree)} == RECORDING
    for name in RECORDING:
        assert "record_model_invocation" in _names(modules[name]), name


def test_a_client_is_built_only_where_it_is_handed_on_to_code_that_records() -> None:
    modules = _modules()

    building = {name for name, tree in modules.items() if "build_client" in _names(tree)}
    adapters = {
        name
        for name, tree in modules.items()
        if not name.startswith("llm/adapters/")
        and any(
            isinstance(node, ast.ImportFrom)
            and (node.module or "").startswith("groundscribe.llm.adapters")
            for node in ast.walk(tree)
        )
    }

    assert building - {"llm/factory.py"} == BUILDING
    assert adapters == {"llm/factory.py"}
