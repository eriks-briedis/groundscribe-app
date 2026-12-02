"""The draft_article job, end to end against a scripted model."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from urllib.parse import quote

import pytest
from sqlalchemy import select, text
from sqlalchemy.engine import Engine

from account_helpers import Browser, SteppedClock
from checking_helpers import HookedClient
from connection_helpers import (
    KEY_UNREADABLE,
    Clients,
    lose_the_keys,
    refusing,
    saved,
    working_endpoint,
)
from drafting_helpers import (
    ARTICLE,
    DRAFT,
    add_source,
    article_id_of,
    ask,
    deltas,
    draft,
    drafting_worker,
    events_of,
    job_of,
    new_project,
    say,
    serve,
    state,
)
from groundscribe.app.runtime import Runtime
from groundscribe.connections.models import ModelConnection
from groundscribe.db import create_engine
from groundscribe.document.text import count_words
from groundscribe.domain.models import ArtifactSnapshot
from groundscribe.jobs.enums import JobStatus
from groundscribe.jobs.pacing import DELTA_CHARS
from groundscribe.jobs.queue import JobQueue
from groundscribe.llm.endpoint import MODEL_ENDPOINTS_ENV
from groundscribe.llm.errors import LLMNetworkError
from groundscribe.llm.fake import InjectableFailure
from groundscribe.llm.protocol import LLMRequest
from groundscribe.provenance.enums import InvocationOutcome, OperationStatus
from groundscribe.provenance.models import ModelInvocation, Operation
from job_helpers import transactions
from log_helpers import Captured
from project_helpers import article_path
from streaming_helpers import StreamingClient

# ---------------------------------------------------------------- the draft arriving


async def test_the_draft_arrives_in_pieces_and_ends_with_the_article_and_what_it_was_made_from(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    saved(writer)
    project = new_project(writer)
    await add_source(check_runtime, writer, project["id"])
    wrapped = f"```markdown\n{ARTICLE * 3}```"
    say(drafter, wrapped, size=30)

    job = await draft(check_runtime, writer, project, pointers="Why the eval failed")

    assert job.status is JobStatus.SUCCEEDED
    assert job.result == {
        "markdown": (ARTICLE * 3).strip(),
        "words": count_words(ARTICLE * 3),
        "sources_used": 1,
        "sources_cut": False,
    }
    names = [name for name, _ in events_of(check_runtime, job.id)]
    assert names[0] == "job.claimed"
    assert names[-2:] == ["draft.done", "job.completed"]
    assert set(names[1:-2]) == {"draft.delta"}
    events = events_of(check_runtime, job.id)
    assert dict(events)["draft.done"] == job.result
    assert dict(events)["job.completed"] == {"result": job.result}
    assert writer.get(f"/jobs/{job.id}/events").text.count("draft.delta") >= 1


async def test_the_pieces_in_order_are_the_text_as_the_model_wrote_it_before_it_is_tidied(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    saved(writer)
    project = new_project(writer)
    wrapped = f"```markdown\n{ARTICLE * 3}```"
    say(drafter, wrapped, size=10)

    job = await draft(check_runtime, writer, project, pointers="Why the eval failed")

    pieces = deltas(check_runtime, job.id)
    assert "".join(pieces) == wrapped
    assert job.result["markdown"] == (ARTICLE * 3).strip()
    assert all(len(piece) >= DELTA_CHARS for piece in pieces[:-1])
    assert len(pieces) < len(wrapped) / 10 / 5


async def test_a_short_draft_is_one_piece_flushed_at_the_end(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    saved(writer)
    project = new_project(writer)
    say(drafter, size=7)

    job = await draft(check_runtime, writer, project, pointers="Why the eval failed")

    assert deltas(check_runtime, job.id) == [ARTICLE]
    assert job.result["words"] == count_words(ARTICLE)


async def test_the_model_is_called_with_the_brief_the_sources_and_the_budget_of_the_length(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    saved(writer)
    project = new_project(writer)
    await add_source(check_runtime, writer, project["id"])
    say(drafter)

    await draft(
        check_runtime,
        writer,
        project,
        pointers="Why the eval failed",
        notes="I did not expect the reranker to matter.",
        reader="Engineers who run evals",
        voice="Dry and plain",
        length="long",
    )

    (request,) = drafter.streams
    prompt = request.user_text()
    assert "Why the eval failed" in prompt
    assert "I did not expect the reranker to matter." in prompt
    assert "Engineers who run evals" in prompt
    assert "Dry and plain" in prompt
    assert "1,500 to 2,000 words" in prompt
    assert '<source name="eval-run-notes.md">' in prompt
    assert "Failed: Q3, Q5, Q8, Q9. All four are multi-hop." in prompt
    assert request.runtime is not None
    assert request.runtime.max_output_tokens == 24_000
    assert request.output_schema is None


@pytest.mark.parametrize(
    ("length", "tokens"), [("short", 16_000), ("medium", 20_000), ("long", 24_000)]
)
async def test_the_output_budget_follows_the_length_whatever_the_connection_says(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient, length: str, tokens: int
) -> None:
    saved(writer)
    project = new_project(writer)
    say(drafter)

    await draft(check_runtime, writer, project, pointers="x", length=length)

    assert drafter.streams[0].runtime is not None
    assert drafter.streams[0].runtime.max_output_tokens == tokens


async def test_through_a_real_client_the_request_is_streamed_with_the_budget_and_the_text_arrives(
    writer: Browser, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    saved(writer)
    project = new_project(writer)
    endpoint = Clients(working_endpoint)
    monkeypatch.setattr("groundscribe.connections.targets.build_client", endpoint)

    job = await draft(check_runtime, writer, project, pointers="Why the eval failed")

    (sent,) = endpoint.requests
    body = json.loads(sent.content)
    assert (body["stream"], body["max_completion_tokens"]) == (True, 20_000)
    assert (job.status, job.result["markdown"]) == (JobStatus.SUCCEEDED, "ready")
    assert deltas(check_runtime, job.id) == ["ready"]


# ---------------------------------------------------------------- what is sent


async def test_without_sources_the_prompt_says_so_and_the_draft_is_written_from_the_brief(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    saved(writer)
    project = new_project(writer)
    say(drafter)

    job = await draft(check_runtime, writer, project, pointers="Why the eval failed")

    prompt = drafter.streams[0].user_text()
    assert "There are no sources for this draft" in prompt
    assert "<source" not in prompt
    assert (job.status, job.result["sources_used"], job.result["sources_cut"]) == (
        JobStatus.SUCCEEDED,
        0,
        False,
    )
    assert job.result["markdown"] == ARTICLE.strip()


async def test_with_no_sources_chosen_the_sources_of_the_project_are_not_sent(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    saved(writer)
    project = new_project(writer)
    await add_source(check_runtime, writer, project["id"])
    say(drafter)

    job = await draft(check_runtime, writer, project, pointers="Why", source_ids=[])

    prompt = drafter.streams[0].user_text()
    assert "Q3" not in prompt
    assert "There are no sources for this draft" in prompt
    assert job.result["sources_used"] == 0


async def test_only_the_chosen_sources_are_sent(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    saved(writer)
    project = new_project(writer)
    await add_source(check_runtime, writer, project["id"])
    lunch = await add_source(
        check_runtime, writer, project["id"], "lunch-plans.md", b"Lunch is at noon on Friday.\n"
    )
    say(drafter)

    job = await draft(check_runtime, writer, project, pointers="Why", source_ids=[lunch["id"]])

    prompt = drafter.streams[0].user_text()
    assert "Lunch is at noon on Friday." in prompt
    assert "Q3" not in prompt
    assert job.result["sources_used"] == 1


async def test_every_source_that_was_read_is_sent_when_none_are_chosen_and_the_rest_are_skipped(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient, clock: SteppedClock
) -> None:
    saved(writer)
    project = new_project(writer)
    await add_source(check_runtime, writer, project["id"])
    clock.advance(seconds=1)
    await add_source(check_runtime, writer, project["id"], "lunch-plans.md", b"Lunch is at noon.\n")
    await add_source(check_runtime, writer, project["id"], "whiteboard-photo.png", b"\x89PNG")
    await add_source(
        check_runtime, writer, project["id"], "later.md", b"Not read yet.\n", read=False
    )
    say(drafter)

    job = await draft(check_runtime, writer, project, pointers="Why")

    prompt = drafter.streams[0].user_text()
    assert prompt.index('<source name="eval-run-notes.md">') < prompt.index(
        '<source name="lunch-plans.md">'
    )
    assert "whiteboard-photo" not in prompt
    assert "Not read yet." not in prompt
    assert job.result["sources_used"] == 2


async def test_an_earlier_draft_of_the_writer_is_a_sample_of_their_voice_and_not_a_source(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    saved(writer)
    project = new_project(writer)
    await add_source(
        check_runtime,
        writer,
        project["id"],
        "old-draft.md",
        b"I keep my sentences short. I distrust adverbs.\n",
        role="draft",
    )
    say(drafter)

    job = await draft(check_runtime, writer, project, pointers="Why")

    prompt = drafter.streams[0].user_text()
    assert (
        "<writing_sample>\nI keep my sentences short. I distrust adverbs.\n</writing_sample>"
        in prompt
    )
    assert "<source" not in prompt
    assert "There are no sources for this draft" in prompt
    assert job.result["sources_used"] == 0


async def test_source_text_over_the_limit_is_cut_to_the_passages_that_matter_and_the_result_says_so(
    writer: Browser,
    check_runtime: Runtime,
    drafter: StreamingClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("groundscribe.sources.selection.MAX_SOURCE_CHARS", 60)
    saved(writer)
    project = new_project(writer)
    await add_source(check_runtime, writer, project["id"])
    say(drafter)

    job = await draft(check_runtime, writer, project, pointers="Which tests failed? Q3?")

    prompt = drafter.streams[0].user_text()
    assert "[…]\n\nFailed: Q3, Q5, Q8, Q9. All four are multi-hop.\n\n[…]\n</source>" in prompt
    assert "6 of 10" not in prompt
    assert "marks where passages were left out" in prompt
    assert (job.result["sources_used"], job.result["sources_cut"]) == (1, True)


async def test_a_brief_with_only_sources_to_go_on_is_written_from_them(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    saved(writer)
    project = new_project(writer)
    await add_source(check_runtime, writer, project["id"])
    say(drafter)

    job = await draft(check_runtime, writer, project)

    prompt = drafter.streams[0].user_text()
    assert "<pointers>" not in prompt
    assert "6 of 10 tests passed" in prompt
    assert job.status is JobStatus.SUCCEEDED


async def test_a_brief_with_nothing_to_go_on_by_the_time_it_runs_stops_without_calling_the_model(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    saved(writer)
    project = new_project(writer)
    notes = await add_source(check_runtime, writer, project["id"])
    asked = ask(writer, project)
    assert asked.status_code == 202
    assert writer.delete(f"/projects/{project['id']}/sources/{notes['id']}").status_code in (
        200,
        204,
    )

    await drafting_worker(check_runtime).run_until_idle()

    job = job_of(check_runtime, asked.json()["job_id"])
    assert job.status is JobStatus.FAILED
    assert job.error_message == (
        "The draft stopped: no pointers were given, and the chosen sources have no text to "
        "draft from."
    )
    assert drafter.streams == [] and drafter.received_requests == ()
    with check_runtime.read_transaction() as session:
        assert session.scalars(select(Operation)).all() == []


# ---------------------------------------------------------------- what it never holds


async def test_no_transaction_is_held_while_the_model_is_called(
    writer: Browser,
    check_runtime: Runtime,
    file_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A second connection takes the write lock during the call and commits.

    Were the job holding a transaction across the call, that write would wait out
    the busy timeout and fail.
    """
    monkeypatch.setattr("groundscribe.db.BUSY_TIMEOUT_MS", 500)
    other_process = create_engine(file_engine.url.render_as_string(hide_password=False))
    written: list[str] = []

    def write_while_the_model_thinks(request: LLMRequest) -> None:
        with transactions(other_process)() as session:
            written.append(JobQueue(session).enqueue(kind=f"during-{request.call_key}").id)

    saved(writer)
    project = new_project(writer)
    client = HookedClient(write_while_the_model_thinks)
    serve(monkeypatch, client)
    client.script_text(DRAFT, ARTICLE)

    job = await asyncio.wait_for(draft(check_runtime, writer, project, pointers="Why"), timeout=20)
    other_process.dispose()

    assert job.status is JobStatus.SUCCEEDED
    assert len(written) == 1


# ---------------------------------------------------------------- when the endpoint fails


async def test_a_failure_of_the_endpoint_stops_the_job_with_a_sentence_for_the_writer(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    saved(writer)
    project = new_project(writer)
    drafter.script_failure(DRAFT, InjectableFailure.AUTHENTICATION)

    job = await draft(check_runtime, writer, project, pointers="Why")

    assert job.status is JobStatus.FAILED
    assert job.error_message == "The draft stopped: injected LLM failure: authentication."
    assert dict(events_of(check_runtime, job.id))["job.failed"] == {
        "error_type": "DraftStopped",
        "error_message": "The draft stopped: injected LLM failure: authentication.",
    }
    assert "draft.done" not in dict(events_of(check_runtime, job.id))
    assert job.result == {}


async def test_a_stream_that_breaks_after_some_text_fails_the_job_and_does_not_start_again(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    saved(writer)
    project = new_project(writer)
    drafter.script_stream(DRAFT, "# A title\n\n", "and half a", fail_with=LLMNetworkError("reset"))
    say(drafter)

    job = await draft(check_runtime, writer, project, pointers="Why")

    assert job.status is JobStatus.FAILED
    assert job.error_message == (
        "The draft stopped: the stream broke after 21 characters had arrived: reset."
    )
    assert len(drafter.streams) == 1
    assert deltas(check_runtime, job.id) == []


async def test_a_refusal_by_the_model_fails_the_job_with_what_it_said(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    saved(writer)
    project = new_project(writer)
    drafter.script_stream(DRAFT, refusal="I cannot write that.")

    job = await draft(check_runtime, writer, project, pointers="Why")

    assert (job.status, job.error_message) == (
        JobStatus.FAILED,
        "The draft stopped: I cannot write that.",
    )


async def test_an_answer_cut_off_by_the_output_budget_fails_the_job_and_says_what_to_raise(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    saved(writer)
    project = new_project(writer)
    drafter.script_stream(DRAFT, "# A title\n\nand a para", stop_reason="length")

    job = await draft(check_runtime, writer, project, pointers="Why")

    assert job.status is JobStatus.FAILED
    assert "ran out of room to answer" in (job.error_message or "")


async def test_a_connection_removed_before_the_job_runs_stops_it_with_a_sentence(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    saved(writer)
    project = new_project(writer)
    asked = ask(writer, project, pointers="Why")
    assert writer.delete("/settings/model-connection").status_code == 204

    await drafting_worker(check_runtime).run_until_idle()

    job = job_of(check_runtime, asked.json()["job_id"])
    assert (job.status, job.error_message) == (
        JobStatus.FAILED,
        "The draft stopped: Add a model connection in Settings first.",
    )
    assert drafter.streams == []


async def test_a_key_that_cannot_be_read_stops_the_draft_with_a_sentence(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient, tmp_path: Path
) -> None:
    saved(writer)
    project = new_project(writer)
    lose_the_keys(check_runtime, tmp_path)

    job = await draft(check_runtime, writer, project, pointers="Why")

    assert (job.status, job.error_message) == (
        JobStatus.FAILED,
        f"The draft stopped: {KEY_UNREADABLE}",
    )
    assert state(writer, project)["last"]["error"] == f"The draft stopped: {KEY_UNREADABLE}"
    assert drafter.streams == []


async def test_a_fault_nobody_foresaw_tells_the_writer_to_try_again_and_shows_none_of_it(
    writer: Browser,
    check_runtime: Runtime,
    drafter: StreamingClient,
    captured: Captured,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    saved(writer)
    project = new_project(writer)

    def fall_over(*_args: object) -> None:
        raise RuntimeError("a private detail")

    monkeypatch.setattr("groundscribe.drafting.job.choose_material", fall_over)

    job = await draft(check_runtime, writer, project, pointers="Why")

    sentence = "The draft stopped because of an unexpected error. Try again."
    assert (job.status, job.error_message) == (JobStatus.FAILED, sentence)
    assert state(writer, project)["last"]["error"] == sentence
    assert [
        line["error_type"]
        for line in captured.lines()
        if line["event"] == "draft.failed_unexpectedly"
    ] == ["RuntimeError"]
    stream = writer.get(f"/jobs/{job.id}/events").text
    assert "private detail" not in stream and sentence in stream


async def test_an_endpoint_the_installation_does_not_allow_stops_the_draft_with_a_sentence(
    writer: Browser, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    saved(writer, api_type="ollama", base_url="http://127.0.0.1:11434", api_key=None)
    project = new_project(writer)
    monkeypatch.setenv(MODEL_ENDPOINTS_ENV, "public")

    job = await draft(check_runtime, writer, project, pointers="Why")

    assert job.status is JobStatus.FAILED
    assert (job.error_message or "").startswith("The draft stopped: ")
    assert "public internet" in (job.error_message or "")


async def test_a_draft_for_a_project_that_is_gone_does_nothing(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    saved(writer)
    project = new_project(writer)
    asked = ask(writer, project, pointers="Why")
    assert writer.delete(f"/projects/{project['id']}").status_code == 204

    await drafting_worker(check_runtime).run_until_idle()

    job = job_of(check_runtime, asked.json()["job_id"])
    assert (job.status, job.project_id) == (JobStatus.CANCELLED, None)
    assert drafter.streams == []


async def test_an_article_deleted_while_the_model_writes_cancels_the_draft_with_nothing_stored(
    writer: Browser, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch, captured: Captured
) -> None:
    saved(writer)
    project = new_project(writer)
    path = article_path(project)

    def the_writer_deletes_the_article(pieces: int) -> None:
        if pieces == 1:
            assert writer.delete(path).status_code == 204

    client = StreamingClient(after_piece=the_writer_deletes_the_article)
    serve(monkeypatch, client)
    say(client)

    job = await draft(check_runtime, writer, project, pointers="Why")

    assert (job.status, job.article_id) == (JobStatus.CANCELLED, None)
    assert writer.get(f"{path}/document").status_code == 404
    assert [record for record in captured.records if record.levelname == "ERROR"] == []


async def test_a_draft_with_no_owner_is_dropped(check_runtime: Runtime) -> None:
    with check_runtime.transaction() as session:
        job = JobQueue(session).enqueue(
            kind="draft_article",
            payload={
                "pointers": "Why",
                "notes": None,
                "reader": None,
                "length": "medium",
                "voice": None,
                "source_ids": None,
            },
        )

    await drafting_worker(check_runtime).run_until_idle()

    assert (job_of(check_runtime, job.id).status, job_of(check_runtime, job.id).result) == (
        JobStatus.SUCCEEDED,
        {"discarded": True},
    )


# ---------------------------------------------------------------- cancelling


async def test_a_cancelled_draft_stops_reading_the_stream_and_says_nothing_more(
    writer: Browser,
    check_runtime: Runtime,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("groundscribe.jobs.pacing.CANCEL_CHECK_SECONDS", 0)
    saved(writer)
    project = new_project(writer)
    cancelled_after = 6

    def the_writer_cancels(piece: int) -> None:
        if piece == cancelled_after:
            assert writer.delete(f"{article_path(project)}/draft").status_code == 204

    client = StreamingClient(after_piece=the_writer_cancels)
    serve(monkeypatch, client)
    say(client, "".join(f"{number:049d}\n" for number in range(20)), size=50)

    job = await draft(check_runtime, writer, project, pointers="Why")

    assert job.status is JobStatus.CANCELLED
    assert job.result == {}
    assert client.closed_early
    names = [name for name, _ in events_of(check_runtime, job.id)]
    assert "draft.done" not in names
    assert deltas(check_runtime, job.id) == ["".join(f"{n:049d}\n" for n in range(20))[:200]]
    assert names[-1] in ("draft.delta", "job.claimed")
    with check_runtime.read_transaction() as session:
        (operation,) = session.scalars(select(Operation)).all()
        (call,) = session.scalars(select(ModelInvocation)).all()
    assert (operation.status, operation.error) == (
        OperationStatus.FAILED,
        "Cancelled by the writer.",
    )
    assert call.outcome is InvocationOutcome.CANCELLED


async def test_a_draft_cancelled_before_it_ran_is_never_run(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    saved(writer)
    project = new_project(writer)
    asked = ask(writer, project, pointers="Why")
    assert writer.delete(f"{article_path(project)}/draft").status_code == 204

    await drafting_worker(check_runtime).run_until_idle()

    assert job_of(check_runtime, asked.json()["job_id"]).status is JobStatus.CANCELLED
    assert drafter.streams == [] and drafter.received_requests == ()


# ---------------------------------------------------------------- what is recorded of the call


async def test_the_model_call_is_recorded_under_an_operation_that_ends_with_the_job(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    saved(writer)
    project = new_project(writer)
    say(drafter)

    await draft(check_runtime, writer, project, pointers="Why")

    me = writer.user()
    assert me is not None
    with check_runtime.read_transaction() as session:
        (operation,) = session.scalars(select(Operation)).all()
        (call,) = session.scalars(select(ModelInvocation)).all()
        connection = session.scalars(select(ModelConnection)).one()
    assert (
        operation.kind,
        operation.user_id,
        operation.project_id,
        operation.article_id,
    ) == ("draft_article", me["id"], project["id"], article_id_of(project))
    assert (operation.status, operation.error) == (OperationStatus.SUCCEEDED, None)
    assert operation.completed_at is not None
    assert (call.template_id, call.operation_id, call.outcome) == (
        "draft_article",
        operation.id,
        InvocationOutcome.ACCEPTED,
    )
    assert call.model_connection_id == connection.id


async def test_the_operation_of_a_draft_that_stopped_is_failed_and_keeps_its_call(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    saved(writer)
    project = new_project(writer)
    drafter.script_failure(DRAFT, InjectableFailure.AUTHENTICATION)

    await draft(check_runtime, writer, project, pointers="Why")

    with check_runtime.read_transaction() as session:
        (operation,) = session.scalars(select(Operation)).all()
        outcomes = [call.outcome.value for call in session.scalars(select(ModelInvocation))]
    assert operation.status is OperationStatus.FAILED
    assert operation.error == "The draft stopped: injected LLM failure: authentication."
    assert outcomes == ["provider_error"]


async def test_a_draft_that_breaks_for_another_reason_fails_its_operation_with_the_error_type_only(
    writer: Browser,
    check_runtime: Runtime,
    drafter: StreamingClient,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    saved(writer)
    project = new_project(writer)

    async def fall_over(*_args: object, **_kwargs: object) -> str:
        raise RuntimeError("the database fell over with a private detail")

    monkeypatch.setattr("groundscribe.drafting.job.write_draft", fall_over)

    job = await draft(check_runtime, writer, project, pointers="Why")

    assert job.status is JobStatus.FAILED
    with check_runtime.read_transaction() as session:
        (operation,) = session.scalars(select(Operation)).all()
    assert (operation.status, operation.error) == (OperationStatus.FAILED, "RuntimeError")


KEY = "sk-audit-Zq7+Kx/9f3a7c1e5b2d4086"


@pytest.mark.parametrize("status", [401, 400])
async def test_the_key_is_in_no_job_event_record_or_log_even_when_the_endpoint_quotes_it(
    writer: Browser,
    check_runtime: Runtime,
    captured: Captured,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
    status: int,
) -> None:
    saved(writer, api_key=KEY)
    project = new_project(writer)
    await add_source(check_runtime, writer, project["id"])
    endpoint = Clients(refusing(status, f"Refused {KEY}"))
    monkeypatch.setattr("groundscribe.connections.targets.build_client", endpoint)

    job = await draft(check_runtime, writer, project, pointers="Why")

    assert job.status is JobStatus.FAILED
    assert {request.headers["authorization"] for request in endpoint.requests} == {f"Bearer {KEY}"}
    with check_runtime.read_transaction() as session:
        tables = [
            row
            for name in ("jobs", "job_events", "operations", "model_invocations")
            for row in session.execute(text(f"SELECT * FROM {name}"))
        ]
    everything = json.dumps([tuple(row) for row in tables], default=str)
    assert KEY not in everything
    assert quote(KEY, safe="") not in everything
    assert KEY not in captured.received() + " ".join(str(line) for line in captured.lines())
    assert KEY not in "".join(response.text for response in writer.history)
    for path in (tmp_path / "blobs").rglob("*"):
        if path.is_file():
            assert KEY.encode() not in path.read_bytes()


async def test_a_credential_in_a_source_is_sent_to_the_model_and_kept_out_of_the_stored_prompt(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    saved(writer)
    project = new_project(writer)
    credential = "sk-live-Zq7Kx9f3a7c1e5b2d4086abcd"
    data = f"The suite ran. Its token is {credential}.\n".encode()
    await add_source(check_runtime, writer, project["id"], "run.md", data)
    say(drafter)

    await draft(check_runtime, writer, project, pointers="Why")

    assert credential in drafter.streams[0].user_text()
    with check_runtime.read_transaction() as session:
        (call,) = session.scalars(select(ModelInvocation)).all()
        stored = session.get_one(ArtifactSnapshot, call.request_snapshot_id)
        request = check_runtime.blobs.get(stored.content_hash).decode()
    assert "The suite ran." in request
    assert credential not in request
