"""Every feature that calls a model, run against endpoints that fail and quote the key.

One value is planted for each kind of secret (``secret_scan``), each feature is
run end to end, and afterwards the log, every response, every row, every blob
and every job event are searched for it in the forms it is met in. The endpoint
quotes the request it refuses, key included, so a path that lets an endpoint's
words through unscrubbed would show it.
"""

from __future__ import annotations

import json
from typing import Any

import httpx
import pytest

from account_helpers import Browser
from checking_helpers import add_source as add_check_source
from checking_helpers import answer as check_answer
from checking_helpers import check, nothing_new, supports
from claim_helpers import Article, article
from connection_helpers import (
    BASE_URL,
    Clients,
    Handler,
    probed,
    run_test,
    save,
    saved,
    working_endpoint,
)
from document_helpers import comment, doc, heading, paragraph, text
from drafting_helpers import ARTICLE, draft, new_project, say
from drafting_helpers import add_source as add_draft_source
from editing_helpers import (
    FIRST,
    LAST,
    PROPOSE,
    SECOND,
    SENTENCE,
    TITLE,
    answer,
    commented,
    edit,
    listing,
    script,
)
from groundscribe.app.runtime import Runtime
from groundscribe.document import Document
from groundscribe.jobs.enums import JobStatus
from groundscribe.jobs.models import Job
from groundscribe.llm.endpoint import MAX_ERROR_DETAIL, REDACTED_KEY, spellings
from groundscribe.llm.fake import FakeLLMClient
from groundscribe.llm.generation import StructuredGenerator
from hostile_endpoints import FAILURES
from project_helpers import article_path
from review_helpers import article_to_review, run_review
from review_helpers import decide as decide_note
from review_helpers import note as review_note
from review_helpers import say as say_review
from review_helpers import state as review_state
from review_helpers import stop as stop_review
from revision_helpers import article_with_notes, revise
from revision_helpers import decide as decide_revision
from revision_helpers import say as say_revision
from revision_helpers import state as revision_state
from revision_helpers import stop as stop_revision
from secret_scan import (
    ENDPOINT_PASSWORD,
    ENDPOINT_USER,
    MODEL_KEY,
    Scene,
    assert_nothing_leaked,
)
from streaming_helpers import StreamingClient

ENDPOINTS = {
    "openai_compatible": BASE_URL,
    "anthropic": "https://api.example.com",
    "ollama": "http://localhost:11434",
}
CREDENTIALS_IN_THE_URL = f"https://{ENDPOINT_USER}:{ENDPOINT_PASSWORD}@api.example.com/v1"


@pytest.fixture(autouse=True)
def no_waiting_between_tries(monkeypatch: pytest.MonkeyPatch) -> None:
    async def at_once(self: StructuredGenerator, seconds: float) -> None:
        return None

    monkeypatch.setattr(StructuredGenerator, "_wait", at_once)
    monkeypatch.setattr("groundscribe.llm.connection_test.RETRY_PAUSE_SECONDS", 0.0)


def _served_by(monkeypatch: pytest.MonkeyPatch, handler: Handler) -> Clients:
    """Every saved connection is called through the real clients, against ``handler``."""
    endpoint = Clients(handler)
    monkeypatch.setattr("groundscribe.connections.targets.build_client", endpoint)
    return endpoint


def _was_sent_the_key(endpoint: Clients) -> None:
    """Otherwise a clean scan could mean the key never went anywhere."""
    sent = [value for request in endpoint.requests for value in request.headers.values()]
    assert any(MODEL_KEY in value for value in sent)


#: The endpoints whose words, as the writer is shown them, have the key in them to remove.
QUOTE_THE_KEY = {
    "rejected key, as json",
    "forbidden, as text",
    "server error",
    "key shown base64-encoded",
    "redirect to an address with credentials",
}


def _told_briefly_and_without_the_key(behaviour: str, job: Job) -> None:
    """The writer is told in a sentence, with an endpoint's words cut short and the key gone."""
    sentence = job.error_message or ""
    assert len(sentence) <= MAX_ERROR_DETAIL + 150
    if behaviour in QUOTE_THE_KEY:
        assert REDACTED_KEY in sentence


def _read_every_trace(writer: Browser) -> list[dict[str, Any]]:
    """Every call the writer has, as the trace pages show it: the call, its request and answers.

    What each response holds is searched for secrets with the rest of the evidence, because
    the browser's history is part of it.
    """
    page = writer.get("/settings/traces", params={"limit": 100})
    assert page.status_code == 200
    shown = []
    for operation in page.json()["operations"]:
        for call in writer.get(f"/settings/traces/{operation['id']}").json()["calls"]:
            response = writer.get(f"/settings/traces/{operation['id']}/calls/{call['id']}")
            assert response.status_code == 200
            shown.append(response.json())
    return shown


def _watched(writer: Browser, job_id: str) -> None:
    """The job as a browser reads it: its state, and its events as a stream."""
    assert writer.get(f"/jobs/{job_id}").status_code == 200
    stream = writer.get(f"/jobs/{job_id}/events")
    assert stream.status_code == 200
    assert "event: job.status" in stream.text


# ---------------------------------------------------------------- the connection form


@pytest.mark.parametrize("api_type", ENDPOINTS)
@pytest.mark.parametrize("behaviour", FAILURES)
def test_testing_and_saving_a_connection_leaves_no_secret_whatever_the_endpoint_does(
    scene: Scene, clients: Clients, api_type: str, behaviour: str
) -> None:
    clients.handler = FAILURES[behaviour]
    form = {"api_type": api_type, "base_url": ENDPOINTS[api_type], "api_key": MODEL_KEY}

    tested = probed(scene.writer, **form)
    saved(scene.writer, **form, test_id=tested["test_id"])
    probed(scene.writer, **(form | {"api_key": None, "keep_api_key": True}))
    saved(scene.writer, **(form | {"api_key": None, "keep_api_key": True}))
    scene.writer.get("/settings/model-connection")

    _was_sent_the_key(clients)
    _read_every_trace(scene.writer)
    assert_nothing_leaked(scene.evidence)


def test_a_working_endpoint_leaves_no_secret_either(scene: Scene, clients: Clients) -> None:
    clients.handler = working_endpoint

    tested = probed(scene.writer, api_key=MODEL_KEY)
    saved(scene.writer, api_key=MODEL_KEY, test_id=tested["test_id"])
    scene.writer.get("/settings/model-connection")

    _was_sent_the_key(clients)
    _read_every_trace(scene.writer)
    assert_nothing_leaked(scene.evidence)


def test_credentials_in_the_endpoint_address_are_refused_and_never_repeated(
    scene: Scene, clients: Clients
) -> None:
    for send in (run_test, save):
        response = send(scene.writer, base_url=CREDENTIALS_IN_THE_URL, api_key=MODEL_KEY)
        assert response.status_code == 422
        assert response.json()["field"] == "base_url"

    assert clients.requests == []
    assert_nothing_leaked(scene.evidence)


def test_an_address_with_credentials_that_an_endpoint_redirects_to_is_not_repeated(
    scene: Scene, clients: Clients
) -> None:
    clients.handler = FAILURES["redirect to an address with credentials"]

    report = probed(scene.writer, api_key=MODEL_KEY)["report"]

    details = " ".join(check["detail"] for check in report["checks"])
    assert "redirect" in details
    _read_every_trace(scene.writer)
    assert_nothing_leaked(scene.evidence)


# ---------------------------------------------------------------- checking claims


@pytest.mark.parametrize("behaviour", FAILURES)
async def test_a_check_against_a_failing_endpoint_leaves_no_secret(
    scene: Scene, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch, behaviour: str
) -> None:
    saved(scene.writer, api_key=MODEL_KEY)
    run = Article(scene.writer, check_runtime, article())
    await add_check_source(run)
    endpoint = _served_by(monkeypatch, FAILURES[behaviour])

    job = await check(check_runtime, run, "open")

    assert job.status is JobStatus.FAILED
    assert (job.error_message or "").startswith("The check stopped: ")
    _told_briefly_and_without_the_key(behaviour, job)
    _was_sent_the_key(endpoint)
    _watched(scene.writer, job.id)
    assert run.claims()["check"]["last"]["error"] == job.error_message
    _read_every_trace(scene.writer)
    assert_nothing_leaked(scene.evidence)


async def test_a_check_by_a_working_model_leaves_no_secret(
    scene: Scene, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    saved(scene.writer, api_key=MODEL_KEY)
    run = Article(scene.writer, check_runtime, article())
    await add_check_source(run)
    nothing_new(model)
    check_answer(model, supports("C1"))

    job = await check(check_runtime, run, "open")

    assert job.status is JobStatus.SUCCEEDED
    _watched(scene.writer, job.id)
    run.claims()
    _read_every_trace(scene.writer)
    assert_nothing_leaked(scene.evidence)


async def test_every_payload_of_a_recorded_call_is_read_back_without_a_secret(
    scene: Scene, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    saved(scene.writer, api_key=MODEL_KEY)
    run = Article(scene.writer, check_runtime, article())
    await add_check_source(run)
    nothing_new(model)
    check_answer(model, supports("C1"))
    await check(check_runtime, run, "open")

    shown = _read_every_trace(scene.writer)

    assert shown
    for call in shown:
        assert call["request"]["messages"] and call["raw_response"] and call["parsed_response"]
        assert call["request"]["redacted"] is True
    assert_nothing_leaked(scene.evidence)


def _echoing_every_spelling(request: httpx.Request) -> httpx.Response:
    """An endpoint whose answer is the key, written every way a proxy might write it."""
    forms = " ".join(spellings(MODEL_KEY))
    return _completion(f"This is not the answer you asked for: {forms}")


async def test_a_key_the_endpoint_answers_in_any_spelling_is_not_stored_or_shown(
    scene: Scene, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    saved(scene.writer, api_key=MODEL_KEY)
    run = Article(scene.writer, check_runtime, article())
    await add_check_source(run)
    endpoint = _served_by(monkeypatch, _echoing_every_spelling)

    job = await check(check_runtime, run, "open")

    assert job.status is JobStatus.FAILED
    _was_sent_the_key(endpoint)
    shown = _read_every_trace(scene.writer)
    answers = [call["raw_response"] for call in shown if call["raw_response"]]
    assert answers and all("[REDACTED:secret]" in answer for answer in answers)
    assert_nothing_leaked(scene.evidence)


# ---------------------------------------------------------------- drafting


@pytest.mark.parametrize("behaviour", FAILURES)
async def test_a_draft_against_a_failing_endpoint_leaves_no_secret(
    scene: Scene, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch, behaviour: str
) -> None:
    saved(scene.writer, api_key=MODEL_KEY)
    project = new_project(scene.writer)
    await add_draft_source(check_runtime, scene.writer, project["id"])
    endpoint = _served_by(monkeypatch, FAILURES[behaviour])

    job = await draft(check_runtime, scene.writer, project, pointers="Why the eval failed")

    assert job.status is JobStatus.FAILED
    assert (job.error_message or "").startswith("The draft stopped: ")
    _told_briefly_and_without_the_key(behaviour, job)
    _was_sent_the_key(endpoint)
    _watched(scene.writer, job.id)
    assert scene.writer.get(f"{article_path(project)}/draft").json()["last"]["error"] == (
        job.error_message
    )
    _read_every_trace(scene.writer)
    assert_nothing_leaked(scene.evidence)


async def test_a_streamed_draft_leaves_no_secret(
    scene: Scene, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    saved(scene.writer, api_key=MODEL_KEY)
    project = new_project(scene.writer)
    await add_draft_source(check_runtime, scene.writer, project["id"])
    say(drafter, ARTICLE * 3, size=30)

    job = await draft(check_runtime, scene.writer, project, pointers="Why the eval failed")

    assert job.status is JobStatus.SUCCEEDED
    _watched(scene.writer, job.id)
    scene.writer.get(f"{article_path(project)}/draft")
    _read_every_trace(scene.writer)
    assert_nothing_leaked(scene.evidence)


async def test_a_draft_cancelled_while_it_streams_leaves_no_secret(
    scene: Scene, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("groundscribe.jobs.pacing.CANCEL_CHECK_SECONDS", 0)
    saved(scene.writer, api_key=MODEL_KEY)
    project = new_project(scene.writer)

    def the_writer_cancels(piece: int) -> None:
        if piece == 4:
            assert scene.writer.delete(f"{article_path(project)}/draft").status_code == 204

    client = StreamingClient(after_piece=the_writer_cancels)
    monkeypatch.setattr(
        "groundscribe.connections.targets.build_client", lambda api_type, **settings: client
    )
    say(client, ARTICLE * 3, size=30)

    job = await draft(check_runtime, scene.writer, project, pointers="Why")

    assert job.status is JobStatus.CANCELLED
    _watched(scene.writer, job.id)
    _read_every_trace(scene.writer)
    assert_nothing_leaked(scene.evidence)


# ---------------------------------------------------------------- revising the whole article


@pytest.mark.parametrize("behaviour", FAILURES)
async def test_a_revision_against_a_failing_endpoint_leaves_no_secret(
    scene: Scene, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch, behaviour: str
) -> None:
    run = await article_with_notes(scene.writer, check_runtime)
    saved(scene.writer, api_key=MODEL_KEY)
    endpoint = _served_by(monkeypatch, FAILURES[behaviour])

    job = await revise(check_runtime, run)

    assert job.status is JobStatus.FAILED
    assert (job.error_message or "").startswith("The revision stopped: ")
    _told_briefly_and_without_the_key(behaviour, job)
    _was_sent_the_key(endpoint)
    _watched(scene.writer, job.id)
    assert revision_state(run)["last"]["error"] == job.error_message
    _read_every_trace(scene.writer)
    assert_nothing_leaked(scene.evidence)


async def test_a_streamed_revision_leaves_no_secret(
    scene: Scene, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    run = await article_with_notes(scene.writer, check_runtime)
    saved(scene.writer, api_key=MODEL_KEY)
    say_revision(drafter, size=30)

    job = await revise(check_runtime, run)

    assert job.status is JobStatus.SUCCEEDED
    _watched(scene.writer, job.id)
    revision_state(run)
    decide_revision(run, job.id, "accepted")
    _read_every_trace(scene.writer)
    assert_nothing_leaked(scene.evidence)


async def test_a_revision_cancelled_while_it_streams_leaves_no_secret(
    scene: Scene, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("groundscribe.jobs.pacing.CANCEL_CHECK_SECONDS", 0)
    run = await article_with_notes(scene.writer, check_runtime)
    saved(scene.writer, api_key=MODEL_KEY)

    def the_writer_stops_it(piece: int) -> None:
        if piece == 4:
            assert stop_revision(run).status_code == 204

    client = StreamingClient(after_piece=the_writer_stops_it)
    monkeypatch.setattr(
        "groundscribe.connections.targets.build_client", lambda api_type, **settings: client
    )
    say_revision(client, size=30)

    job = await revise(check_runtime, run)

    assert job.status is JobStatus.CANCELLED
    _watched(scene.writer, job.id)
    _read_every_trace(scene.writer)
    assert_nothing_leaked(scene.evidence)


# ---------------------------------------------------------------- the editorial review


@pytest.mark.parametrize("behaviour", FAILURES)
async def test_a_review_against_a_failing_endpoint_leaves_no_secret(
    scene: Scene, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch, behaviour: str
) -> None:
    run = article_to_review(scene.writer, check_runtime)
    saved(scene.writer, api_key=MODEL_KEY)
    endpoint = _served_by(monkeypatch, FAILURES[behaviour])

    job = await run_review(check_runtime, run, brief="for engineers")

    assert job.status is JobStatus.FAILED
    assert (job.error_message or "").startswith("The review stopped: ")
    _told_briefly_and_without_the_key(behaviour, job)
    _was_sent_the_key(endpoint)
    _watched(scene.writer, job.id)
    _read_every_trace(scene.writer)
    assert_nothing_leaked(scene.evidence)


async def test_a_review_that_is_gone_through_and_decided_leaves_no_secret(
    scene: Scene, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = article_to_review(scene.writer, check_runtime)
    saved(scene.writer, api_key=MODEL_KEY)
    say_review(model, review_note(), review_note("structure", "Lead with the failures.", None))

    job = await run_review(check_runtime, run, brief="for engineers")

    assert job.status is JobStatus.SUCCEEDED
    _watched(scene.writer, job.id)
    first, second = review_state(run)["review"]["notes"]
    decide_note(run, first["id"], "discarded")
    decide_note(run, first["id"], "reopened")
    decide_note(run, second["id"], "discarded")
    assert stop_review(run).status_code == 204
    _read_every_trace(scene.writer)
    assert_nothing_leaked(scene.evidence)


# ---------------------------------------------------------------- comments fixed by the model


def _two_passages() -> Document:
    return doc(
        heading(1, TITLE),
        paragraph(2, "Intro. ", text(SENTENCE, comment(FIRST)), ". Closing words."),
        paragraph(3, text(LAST, comment(SECOND))),
    )


def _proposal(replacement: str) -> str:
    return json.dumps({"replacement": replacement, "note": None, "elsewhere": []})


def _completion(content: str) -> httpx.Response:
    return httpx.Response(
        200, json={"choices": [{"message": {"content": content}, "finish_reason": "stop"}]}
    )


@pytest.mark.parametrize("behaviour", FAILURES)
async def test_fixing_comments_against_a_failing_endpoint_leaves_no_secret(
    scene: Scene, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch, behaviour: str
) -> None:
    run = await commented(scene.writer, check_runtime, _two_passages(), FIRST, SECOND)
    saved(scene.writer, api_key=MODEL_KEY)
    endpoint = _served_by(monkeypatch, FAILURES[behaviour])

    job = await edit(check_runtime, run)

    assert job.status is JobStatus.FAILED
    assert (job.error_message or "").startswith("The edits stopped: ")
    _told_briefly_and_without_the_key(behaviour, job)
    _was_sent_the_key(endpoint)
    _watched(scene.writer, job.id)
    assert listing(run)["run"]["last"]["error"] == job.error_message
    _read_every_trace(scene.writer)
    assert_nothing_leaked(scene.evidence)


async def test_an_endpoint_that_fails_after_answering_one_group_leaves_no_secret(
    scene: Scene, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = await commented(scene.writer, check_runtime, _two_passages(), FIRST, SECOND)
    saved(scene.writer, api_key=MODEL_KEY)
    calls: list[httpx.Request] = []

    def answers_once(request: httpx.Request) -> httpx.Response:
        calls.append(request)
        if len(calls) == 1:
            return _completion(_proposal("6 of 10 tests passed"))
        return FAILURES["server error"](request)

    _served_by(monkeypatch, answers_once)

    job = await edit(check_runtime, run)

    assert job.status is JobStatus.FAILED
    assert [item["status"] for item in listing(run)["comments"]].count("proposed") >= 1
    _told_briefly_and_without_the_key("server error", job)
    _watched(scene.writer, job.id)
    _read_every_trace(scene.writer)
    assert_nothing_leaked(scene.evidence)


async def test_a_group_the_model_could_not_answer_leaves_no_secret(
    scene: Scene, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await commented(scene.writer, check_runtime, _two_passages(), FIRST, SECOND)
    saved(scene.writer, api_key=MODEL_KEY)
    script(model, answer("6 of 10 tests passed"))
    model.script_refusal(PROPOSE, f"I will not repeat {REDACTED_KEY}")

    job = await edit(check_runtime, run)

    assert job.status is JobStatus.SUCCEEDED
    _watched(scene.writer, job.id)
    listing(run)
    _read_every_trace(scene.writer)
    assert_nothing_leaked(scene.evidence)
