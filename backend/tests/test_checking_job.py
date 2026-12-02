"""The check_claims job, end to end against a scripted model."""

from __future__ import annotations

import asyncio
import json
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any
from urllib.parse import quote

import pytest
from sqlalchemy import select, text
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from account_helpers import Browser, SteppedClock
from checking_helpers import (
    CHECK,
    DETECT,
    EVAL_NOTES,
    OPINION,
    PASSED,
    PASSED_LINE,
    RERANKER_LINE,
    RERANKER_OFF,
    HookedClient,
    add_source,
    answer,
    ask,
    check,
    checking_worker,
    contradicts,
    detected,
    events_of,
    jobs,
    nothing_new,
    serve,
    started,
    supports,
    two_sentences,
    verdict,
)
from claim_helpers import CLAIM, Article, article, passage, two_claims
from connection_helpers import KEY_UNREADABLE, Clients, lose_the_keys, refusing, saved
from document_helpers import block_id, claimed, doc, heading, paragraph
from groundscribe.app.runtime import Runtime
from groundscribe.checking.request import CHECK_CLAIMS
from groundscribe.claims.enums import CheckOutcome
from groundscribe.connections.models import ModelConnection
from groundscribe.db import create_engine
from groundscribe.document import Document
from groundscribe.jobs.enums import JobStatus
from groundscribe.jobs.models import Job
from groundscribe.jobs.queue import JobQueue
from groundscribe.jobs.worker import JobContext, JobOutcome, Worker
from groundscribe.llm.endpoint import MODEL_ENDPOINTS_ENV
from groundscribe.llm.errors import LLMContextOverflow
from groundscribe.llm.fake import FakeLLMClient, InjectableFailure
from groundscribe.llm.protocol import LLMRequest, LLMResponse
from groundscribe.provenance.enums import OperationStatus
from groundscribe.provenance.models import ModelInvocation, Operation
from job_helpers import transactions
from log_helpers import Captured
from source_helpers import source

# ---------------------------------------------------------------- the acceptance case


async def test_a_claim_is_linked_to_the_line_that_says_it_and_stale_once_the_figure_changes(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    nothing_new(model)
    answer(model, supports("C1"))

    job = await check(check_runtime, run)

    assert (job.status, job.result) == (
        JobStatus.SUCCEEDED,
        {
            "checked": 1,
            "proposed": 0,
            "discarded": 0,
            "unjudged": 0,
            "rejected_detections": 0,
            "capped": False,
            "revision_ordinal": 1,
            "note": None,
        },
    )
    found = run.claim()
    assert (found["state"], found["reason"], found["kind"]) == (
        "evidence_linked",
        "The source reports the same count.",
        "factual",
    )
    assert found["checked_by"] == "example-model via My endpoint"
    (link,) = found["evidence"]
    assert (link["stance"], link["attached_by"], link["quote"], link["stale"]) == (
        "supports",
        "model",
        PASSED,
        False,
    )
    assert (link["locator"], link["segment_text"]) == (
        {"line_start": 1, "line_end": 1},
        PASSED_LINE,
    )

    run.save(article("9 of 10 tests passed"), checkpoint=True)

    assert run.state() == "needs_rechecking"
    assert [(item["id"], item["stale"]) for item in run.claim()["evidence"]] == [
        (link["id"], False)
    ]

    nothing_new(model)
    answer(model, contradicts("C1"))
    await check(check_runtime, run)

    found = run.claim()
    assert (found["state"], found["reason"]) == (
        "contradicted",
        "The source reports a different count.",
    )
    assert [(item["stance"], item["quote"]) for item in found["evidence"]] == [
        ("contradicts", PASSED)
    ]
    checks = [(kind, summary) for kind, summary in run.history() if kind in ("checked", "edited")]
    assert checks == [
        ("checked", "Checked: supported by eval-run-notes.md, line 1."),
        ("edited", "You changed the sentence. The earlier judgement no longer applied."),
        ("checked", "Checked: contradicted by eval-run-notes.md, line 1."),
    ]


async def test_a_model_that_supports_a_changed_figure_with_the_old_passage_is_not_believed(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article("9 of 10 tests passed"))
    nothing_new(model)
    answer(model, supports("C1"))

    await check(check_runtime, run)

    found = run.claim()
    assert (found["state"], found["reason"], found["evidence"]) == (
        "unsupported",
        "The linked passage does not contain the figure 9.",
        [],
    )
    assert run.history()[-1] == ("checked", "Checked: not supported by the supplied sources.")


# ---------------------------------------------------------------- what it reports


def _sentences(count: int) -> Document:
    """``count`` claims, each its whole paragraph, all about the one source passage."""
    return doc(
        *(
            claimed(number, f"claim0000{number}", f"Sentence {number} about {PASSED}", after="")
            for number in range(1, count + 1)
        )
    )


def _prompts(client: FakeLLMClient) -> list[str]:
    return [request.user_text() for request in client.received_requests]


async def test_the_job_reports_its_progress_and_what_it_found(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, two_claims())
    nothing_new(model)
    answer(model, supports("C1"), contradicts("C2", "P2", RERANKER_LINE))

    job = await check(check_runtime, run)

    assert [name for name, _ in events_of(check_runtime, job.id)] == [
        "job.claimed",
        "claims.progress",
        "claims.checked",
        "job.completed",
    ]
    events = dict(events_of(check_runtime, job.id))
    assert events["claims.progress"] == {"done": 2, "total": 2}
    assert events["claims.checked"] == job.result
    assert events["job.completed"] == {"result": job.result}
    assert (job.result["checked"], job.result["discarded"], job.result["unjudged"]) == (2, 0, 0)
    assert "claims.checked" in writer.get(f"/jobs/{job.id}/events").text


async def test_progress_is_reported_after_each_batch_of_claims(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, _sentences(7))
    answer(model, *(verdict(f"C{n}") for n in range(1, 7)))
    answer(model, verdict("C1"))

    job = await check(check_runtime, run, "open")

    assert [
        body for name, body in events_of(check_runtime, job.id) if name == "claims.progress"
    ] == [
        {"done": 6, "total": 7},
        {"done": 7, "total": 7},
    ]
    assert len(model.received_requests) == 2


async def test_a_claim_no_passage_mentions_is_not_sent_to_the_model(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(
        writer, check_runtime, doc(claimed(2, CLAIM, "Quarterly revenue doubled", after=""))
    )

    job = await check(check_runtime, run, "open")

    assert model.received_requests == ()
    assert run.claim()["state"] == "unsupported"
    assert run.claim()["reason"] == "No passage in the supplied sources mentions this."
    assert (job.result["checked"], job.result["unjudged"]) == (1, 0)
    assert [
        body for name, body in events_of(check_runtime, job.id) if name == "claims.progress"
    ] == [{"done": 1, "total": 1}]


async def test_a_claim_the_model_gave_no_verdict_for_is_left_as_it_was_and_counted(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, _sentences(2))
    answer(model, supports("C1"))

    job = await check(check_runtime, run, "open")

    assert (job.result["checked"], job.result["unjudged"]) == (1, 1)
    assert run.state("claim00002") == "unchecked"


async def _article_with_no_source_text(
    writer: Browser, check_runtime: Runtime, document: Document
) -> Article:
    """An article whose only sources are a draft and a file that cannot be read."""
    saved(writer)
    run = Article(writer, check_runtime, document)
    await add_source(run, "old-draft.md", EVAL_NOTES.encode())
    await add_source(run, "whiteboard-photo.png", b"\x89PNG")
    (draft,) = [
        s
        for s in writer.get(f"/projects/{run.project_id}/sources").json()
        if s["name"].endswith("md")
    ]
    writer.patch(f"/projects/{run.project_id}/sources/{draft['id']}", json={"role": "draft"})
    return run


@pytest.mark.parametrize(("scope", "body"), [("open", {}), ("claims", {"claim_ids": [CLAIM]})])
async def test_with_no_source_to_check_against_an_open_or_named_check_does_not_call_the_model(
    writer: Browser,
    check_runtime: Runtime,
    model: FakeLLMClient,
    scope: str,
    body: dict[str, Any],
) -> None:
    run = await _article_with_no_source_text(writer, check_runtime, article())

    job = await check(check_runtime, run, scope, **body)

    assert job.status is JobStatus.SUCCEEDED
    assert job.result == {"checked": 0, "proposed": 0, "discarded": 0, "note": "no_sources"}
    assert model.received_requests == ()
    assert run.state() == "unchecked"
    assert [name for name, _ in events_of(check_runtime, job.id)][-3:] == [
        "job.claimed",
        "claims.checked",
        "job.completed",
    ]
    with check_runtime.read_transaction() as session:
        assert session.scalars(select(Operation)).all() == []


async def test_with_no_source_to_check_against_a_full_check_finds_claims_and_leaves_them_unchecked(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await _article_with_no_source_text(writer, check_runtime, two_sentences())
    model.script_response(DETECT, detected((block_id(2), PASSED), (block_id(2), RERANKER_OFF)))

    job = await check(check_runtime, run)

    assert job.status is JobStatus.SUCCEEDED
    assert job.result == {
        "checked": 0,
        "proposed": 2,
        "discarded": 0,
        "unjudged": 0,
        "rejected_detections": 0,
        "capped": False,
        "revision_ordinal": 1,
        "note": "no_sources",
    }
    assert [request.call_key for request in model.received_requests] == [DETECT]
    pending = run.claims()["pending"]
    assert sorted((c["text"], c["state"], c["reason"], c["origin"]) for c in pending) == [
        (PASSED, "unchecked", "No sources yet. Add a source to check this.", "model_check"),
        (RERANKER_OFF, "unchecked", "No sources yet. Add a source to check this.", "model_check"),
    ]
    assert all(c["checked_at"] is None and c["evidence"] == [] for c in pending)


async def test_claims_found_with_no_sources_are_judged_by_an_open_check_once_a_source_is_ready(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient, clock: SteppedClock
) -> None:
    run = await _article_with_no_source_text(writer, check_runtime, two_sentences())
    model.script_response(DETECT, detected((block_id(2), PASSED)))
    await check(check_runtime, run)
    (found,) = run.claims()["pending"]
    # The web app marks the sentence and saves it.
    run.save(
        doc(
            heading(1, "Notes on a failed retrieval eval"),
            claimed(2, found["id"], PASSED, before="We ran the suite and ", after=f". {OPINION}."),
        )
    )
    assert run.state(found["id"]) == "unchecked"
    clock.advance(minutes=1)
    await add_source(run, "eval-run-notes-2.md", EVAL_NOTES.encode())
    answer(model, supports("C1"))

    job = await check(check_runtime, run, "open")

    assert (job.result["checked"], run.state(found["id"])) == (1, "evidence_linked")


async def test_a_check_for_a_project_that_is_gone_does_nothing(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    asked = ask(run)
    assert writer.delete(f"/projects/{run.project_id}").status_code == 204

    await checking_worker(check_runtime).run_until_idle()

    with check_runtime.read_transaction() as session:
        job = session.get_one(Job, asked.json()["job_id"])
    assert (job.status, job.project_id) == (JobStatus.CANCELLED, None)
    assert model.received_requests == ()


async def test_an_article_deleted_during_the_call_cancels_the_check_with_nothing_stored(
    writer: Browser, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch, captured: Captured
) -> None:
    run = await started(writer, check_runtime, article())

    def hook(_request: object) -> None:
        if writer.get(f"{run.path}/document").status_code == 200:
            assert writer.delete(run.path).status_code == 204

    client = HookedClient(hook)
    serve(monkeypatch, client)
    nothing_new(client)
    answer(client, supports("C1"))
    asked = ask(run)

    await checking_worker(check_runtime).run_until_idle()

    with check_runtime.read_transaction() as session:
        job = session.get_one(Job, asked.json()["job_id"])
    assert (job.status, job.article_id) == (JobStatus.CANCELLED, None)
    assert [record for record in captured.records if record.levelname == "ERROR"] == []


# ---------------------------------------------------------------- what it looks at


def _states(writer: Browser, check_runtime: Runtime) -> Article:
    """An unchecked claim, a linked one and a resolved one, as three paragraphs."""
    run = Article(
        writer,
        check_runtime,
        doc(
            claimed(1, "claim00001", f"First {PASSED}", after=""),
            claimed(2, "claim00002", f"Second {PASSED}", after=""),
            claimed(3, "claim00003", f"Third {PASSED}", after=""),
        ),
    )
    run.check(CheckOutcome.EVIDENCE_LINKED, claim_id="claim00002")
    assert run.resolve("claim00003", reason="source_wrong").status_code == 200
    return run


@pytest.mark.parametrize(
    ("scope", "body", "judged"),
    [
        ("all", {}, ["First", "Second"]),
        ("open", {}, ["First"]),
        ("claims", {"claim_ids": ["claim00003", "claim00099"]}, ["Third"]),
        ("claims", {"claim_ids": ["claim00001", "claim00002"]}, ["First", "Second"]),
    ],
)
async def test_each_scope_judges_the_claims_it_names_and_resolved_ones_only_when_asked_for(
    writer: Browser,
    check_runtime: Runtime,
    model: FakeLLMClient,
    scope: str,
    body: dict[str, Any],
    judged: list[str],
) -> None:
    saved(writer)
    run = _states(writer, check_runtime)
    await add_source(run)
    answer(model, *(verdict(f"C{n}") for n in range(1, len(judged) + 1)))

    await check(check_runtime, run, scope, **body)

    (prompt,) = _prompts(model)
    asked = [
        line.split(": ", 1)[1].split(" ")[0]
        for line in prompt.splitlines()
        if line.startswith("Claim C")
    ]
    assert asked == judged


async def test_a_resolved_claim_that_is_named_is_assessed_and_stays_resolved(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    saved(writer)
    run = _states(writer, check_runtime)
    await add_source(run)
    answer(model, verdict("C1"))

    await check(check_runtime, run, "claims", claim_ids=["claim00003"])

    found = run.claim("claim00003")
    assert (found["state"], found["checked_by"]) == ("resolved", "example-model via My endpoint")


async def test_a_source_added_later_lets_an_open_check_settle_a_claim_that_had_no_support(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient, clock: SteppedClock
) -> None:
    run = await started(writer, check_runtime, article())
    (notes,) = writer.get(f"/projects/{run.project_id}/sources").json()
    writer.patch(f"/projects/{run.project_id}/sources/{notes['id']}", json={"role": "draft"})
    await add_source(run, "lunch-plans.md", b"Lunch is at noon on Friday.\n")
    await check(check_runtime, run, "open")
    assert run.state() == "unsupported"
    assert model.received_requests == ()

    clock.advance(minutes=1)
    await add_source(run, "eval-run-notes-2.md", EVAL_NOTES.encode())
    answer(model, supports("C1"))
    job = await check(check_runtime, run, "open")

    assert (job.result["checked"], run.state()) == (1, "evidence_linked")
    assert [e["source"]["name"] for e in run.claim()["evidence"]] == ["eval-run-notes-2.md"]


async def test_a_claim_the_writer_linked_by_hand_is_judged_against_that_passage_first(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    (notes,) = writer.get(f"/projects/{run.project_id}/sources").json()
    assert (
        run.attach(CLAIM, **passage(source(writer, run.project_id, notes["id"]), 2)).status_code
        == 201
    )
    nothing_new(model)
    answer(model, verdict("C1"))

    await check(check_runtime, run)

    prompt = _prompts(model)[1]
    assert prompt.index(f"[P1] eval-run-notes.md, line 5\n{RERANKER_LINE}") < prompt.index("[P2]")


# ---------------------------------------------------------------- finding claims


async def test_assertions_the_model_finds_become_claims_waiting_to_be_marked(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    opinion = "I read the reranker run as a decent first result"
    sentence = f"We ran the suite and {PASSED}. {RERANKER_OFF}. {opinion}."
    run = await started(writer, check_runtime, doc(heading(1, "Notes"), paragraph(2, sentence)))
    model.script_response(
        DETECT,
        detected(
            (block_id(2), PASSED),
            (block_id(2), RERANKER_OFF),
            (block_id(2), opinion),
            (block_id(2), "A sentence that is not there"),
        ),
    )
    answer(
        model,
        supports("C1"),
        contradicts("C2", "P2", RERANKER_LINE),
        verdict("C3", "interpretation", verdict="not_factual", reason="The author's view."),
    )

    job = await check(check_runtime, run)

    assert job.result == {
        "checked": 2,
        "proposed": 2,
        "discarded": 0,
        "unjudged": 0,
        "rejected_detections": 2,
        "capped": False,
        "revision_ordinal": 1,
        "note": None,
    }
    pending = run.claims()["pending"]
    assert sorted((c["text"], c["state"], c["origin"]) for c in pending) == [
        (PASSED, "evidence_linked", "model_check"),
        (RERANKER_OFF, "contradicted", "model_check"),
    ]
    assert run.claims()["claims"] == []
    assert [
        (name, body) for name, body in events_of(check_runtime, job.id) if name == "claims.progress"
    ] == [("claims.progress", {"done": 3, "total": 3})]
    detect_prompt = _prompts(model)[0]
    assert f"[{block_id(2)}]\n{sentence}" in detect_prompt


async def test_a_sentence_the_writer_took_out_as_not_a_claim_is_not_proposed_by_the_next_check(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    # "Not a factual claim": the web app takes the mark off the sentence and saves.
    run.save(
        doc(
            heading(1, "Notes on a failed retrieval eval"),
            paragraph(2, f"We reran the suite: {PASSED}."),
        )
    )
    assert run.claims("detached")["claims"][0]["attached"] is False
    model.script_response(DETECT, detected((block_id(2), PASSED)))

    job = await check(check_runtime, run)

    assert (job.result["proposed"], job.result["rejected_detections"]) == (0, 1)
    assert run.claims()["pending"] == []
    assert [request.call_key for request in model.received_requests] == [DETECT]


async def test_a_sentence_put_back_in_the_article_as_a_claim_is_no_longer_declined(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    plain = doc(
        heading(1, "Notes on a failed retrieval eval"),
        paragraph(2, f"We reran the suite: {PASSED}."),
    )
    run.save(plain)
    run.save(article())
    run.save(plain)
    run.save(article())
    nothing_new(model)
    answer(model, supports("C1"))

    job = await check(check_runtime, run)

    assert (job.result["checked"], run.state()) == (1, "evidence_linked")


async def test_a_check_that_only_looks_at_claims_never_asks_for_new_ones(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    answer(model, verdict("C1"))

    await check(check_runtime, run, "open")

    assert [request.call_key for request in model.received_requests] == [CHECK]


# ---------------------------------------------------------------- a draft changing while it runs


async def test_a_check_that_ends_after_another_sentence_was_edited_keeps_the_rest(
    writer: Browser, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = await started(writer, check_runtime, _two_claims())

    def the_writer_edits_the_second_sentence(request: LLMRequest) -> None:
        run.save(
            doc(
                claimed(1, "claim00001", PASSED, after=""),
                claimed(2, "claim00002", "The reranker was off for this run", after=""),
            ),
            checkpoint=True,
        )

    client = HookedClient(the_writer_edits_the_second_sentence)
    serve(monkeypatch, client)
    answer(
        client,
        supports("C1"),
        supports("C2", "P2", RERANKER_LINE, reason="The source reports the same."),
    )

    job = await check(check_runtime, run, "open")

    assert (job.status, job.result["checked"], job.result["discarded"]) == (
        JobStatus.SUCCEEDED,
        1,
        1,
    )
    assert run.state("claim00001") == "evidence_linked"
    second = run.claim("claim00002")
    assert (second["state"], second["checked_at"], second["evidence"]) == ("unchecked", None, [])
    assert [kind for kind, _ in run.history("claim00002")] == ["created", "edited"]
    assert len(jobs(check_runtime, run.id)) == 1


def _two_claims() -> Document:
    return doc(
        claimed(1, "claim00001", PASSED, after=""),
        claimed(2, "claim00002", "The reranker was on for this run", after=""),
    )


# ---------------------------------------------------------------- what it never holds


async def test_no_transaction_is_held_while_the_model_is_called(
    writer: Browser,
    check_runtime: Runtime,
    file_engine: Engine,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A second connection takes the write lock during each call and commits.

    Were the job holding a transaction across a call, that write would wait out
    the busy timeout and fail.
    """
    monkeypatch.setattr("groundscribe.db.BUSY_TIMEOUT_MS", 500)
    other_process = create_engine(file_engine.url.render_as_string(hide_password=False))
    written: list[str] = []

    def write_while_the_model_thinks(request: LLMRequest) -> None:
        with transactions(other_process)() as session:
            written.append(JobQueue(session).enqueue(kind=f"during-{request.call_key}").id)

    run = await started(writer, check_runtime, article())
    client = HookedClient(write_while_the_model_thinks)
    serve(monkeypatch, client)
    nothing_new(client)
    answer(client, supports("C1"))

    job = await asyncio.wait_for(check(check_runtime, run), timeout=20)
    other_process.dispose()

    assert (job.status, run.state()) == (JobStatus.SUCCEEDED, "evidence_linked")
    assert len(written) == 2


# ---------------------------------------------------------------- when the endpoint fails


async def test_a_failure_of_the_endpoint_stops_the_job_with_a_sentence_and_keeps_earlier_batches(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, _sentences(7))
    answer(model, *(verdict(f"C{n}") for n in range(1, 7)))
    model.script_failure(CHECK, InjectableFailure.AUTHENTICATION)

    job = await check(check_runtime, run, "open")

    assert job.status is JobStatus.FAILED
    assert job.error_message == "The check stopped: injected LLM failure: authentication."
    assert [run.state(f"claim0000{n}") for n in range(1, 8)] == ["unsupported"] * 6 + ["unchecked"]
    assert dict(events_of(check_runtime, job.id))["job.failed"] == {
        "error_type": "CheckStopped",
        "error_message": "The check stopped: injected LLM failure: authentication.",
    }


async def test_a_failure_while_finding_claims_stops_the_job_before_anything_is_judged(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    model.script_failure(DETECT, InjectableFailure.AUTHENTICATION)

    job = await check(check_runtime, run)

    assert job.status is JobStatus.FAILED
    assert (job.error_message or "").startswith("The check stopped: ")
    assert run.state() == "unchecked"


async def test_a_connection_removed_before_the_job_runs_stops_it_with_a_sentence(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    asked = ask(run)
    assert writer.delete("/settings/model-connection").status_code == 204

    await checking_worker(check_runtime).run_until_idle()

    with check_runtime.read_transaction() as session:
        job = session.get_one(Job, asked.json()["job_id"])
    assert (job.status, job.error_message) == (
        JobStatus.FAILED,
        "The check stopped: Add a model connection in Settings first.",
    )


async def test_a_cancelled_check_applies_what_was_judged_and_asks_for_no_more(
    writer: Browser, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = await started(writer, check_runtime, _sentences(7))

    def the_writer_cancels(request: LLMRequest) -> None:
        with check_runtime.transaction() as session:
            queue = JobQueue(session)
            queue.cancel(session.get_one(Job, jobs(check_runtime, run.id)[0].id))

    client = HookedClient(the_writer_cancels)
    serve(monkeypatch, client)
    answer(client, *(verdict(f"C{n}") for n in range(1, 7)))

    job = await check(check_runtime, run, "open")

    assert job.status is JobStatus.CANCELLED
    assert len(client.received_requests) == 1
    assert [run.state(f"claim0000{n}") for n in range(1, 8)] == ["unsupported"] * 6 + ["unchecked"]


# ---------------------------------------------------------------- what is recorded of the calls


async def test_the_model_calls_are_recorded_under_an_operation_that_ends_with_the_job(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    nothing_new(model)
    answer(model, supports("C1"))

    await check(check_runtime, run)

    me = writer.user()
    assert me is not None
    with check_runtime.read_transaction() as session:
        (operation,) = session.scalars(select(Operation)).all()
        calls = session.scalars(
            select(ModelInvocation).order_by(ModelInvocation.started_at, ModelInvocation.id)
        ).all()
        connection = session.scalars(select(ModelConnection)).one()
    assert (
        operation.kind,
        operation.user_id,
        operation.project_id,
        operation.article_id,
    ) == (
        "check_claims",
        me["id"],
        run.project_id,
        run.id,
    )
    assert (operation.status, operation.error) == (OperationStatus.SUCCEEDED, None)
    assert operation.completed_at is not None
    assert sorted((call.template_id, call.operation_id, call.outcome.value) for call in calls) == [
        ("check_claims", operation.id, "accepted"),
        ("detect_claims", operation.id, "accepted"),
    ]
    assert {call.model_connection_id for call in calls} == {connection.id}


async def test_the_operation_of_a_check_that_stopped_is_failed_and_keeps_its_calls(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    nothing_new(model)
    model.script_failure(CHECK, InjectableFailure.AUTHENTICATION)

    await check(check_runtime, run)

    with check_runtime.read_transaction() as session:
        (operation,) = session.scalars(select(Operation)).all()
        outcomes = [call.outcome.value for call in session.scalars(select(ModelInvocation))]
    assert operation.status is OperationStatus.FAILED
    assert operation.error == "The check stopped: injected LLM failure: authentication."
    assert sorted(outcomes) == ["accepted", "provider_error"]


@pytest.mark.parametrize(
    "fault",
    [
        RuntimeError("the database fell over with a private detail"),
        OperationalError(
            "INSERT INTO claims (text) VALUES (?)", ("a private detail",), Exception("busy")
        ),
    ],
    ids=["a bug", "a database error"],
)
async def test_a_check_that_breaks_for_another_reason_tells_the_writer_to_try_again(
    writer: Browser,
    check_runtime: Runtime,
    model: FakeLLMClient,
    captured: Captured,
    monkeypatch: pytest.MonkeyPatch,
    fault: Exception,
) -> None:
    run = await started(writer, check_runtime, article())
    nothing_new(model)

    def fall_over(*_args: object, **_kwargs: object) -> None:
        raise fault

    monkeypatch.setattr("groundscribe.checking.job.apply_judgements", fall_over)
    answer(model, supports("C1"))

    job = await check(check_runtime, run)

    sentence = "The check stopped because of an unexpected error. Try again."
    assert (job.status, job.error_message) == (JobStatus.FAILED, sentence)
    assert run.claims()["check"]["last"]["error"] == sentence
    # The operation and the log keep what it was, and the writer is not shown it.
    with check_runtime.read_transaction() as session:
        (operation,) = session.scalars(select(Operation)).all()
    assert (operation.status, operation.error) == (OperationStatus.FAILED, type(fault).__name__)
    assert [
        line["error_type"]
        for line in captured.lines()
        if line["event"] == "check.failed_unexpectedly"
    ] == [type(fault).__name__]
    assert "private detail" not in json.dumps(dict(events_of(check_runtime, job.id)), default=str)


async def test_a_check_that_was_failed_by_anything_but_itself_shows_the_writer_the_same_sentence(
    writer: Browser, check_runtime: Runtime
) -> None:
    saved(writer)
    run = Article(writer, check_runtime, article())
    ask(run)

    async def lost(context: JobContext) -> JobOutcome:
        raise RuntimeError("worker serve stopped reporting; lease expired")

    await Worker(
        transaction=check_runtime.transaction, handlers={CHECK_CLAIMS: lost}
    ).run_until_idle()

    assert run.claims()["check"]["last"]["error"] == (
        "The check stopped because of an unexpected error. Try again."
    )


async def test_a_check_whose_saved_key_can_no_longer_be_read_stops_with_a_sentence(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient, tmp_path: Path
) -> None:
    run = await started(writer, check_runtime, article())
    lose_the_keys(check_runtime, tmp_path)

    job = await check(check_runtime, run)

    assert (job.status, job.error_message) == (
        JobStatus.FAILED,
        f"The check stopped: {KEY_UNREADABLE}",
    )
    assert run.claims()["check"]["last"]["error"] == f"The check stopped: {KEY_UNREADABLE}"
    assert model.received_requests == ()


class _Cancelled(FakeLLMClient):
    """A model whose call is interrupted: the worker is told to stop while it is waited on."""

    async def complete(self, request: LLMRequest) -> LLMResponse:
        task = asyncio.current_task()
        assert task is not None
        task.cancel()
        await asyncio.sleep(0)
        raise AssertionError("the call was not interrupted")


class _Overfull(FakeLLMClient):
    """A model whose context window the prompt overflowed, as on a local server with a small one."""

    async def complete(self, request: LLMRequest) -> LLMResponse:
        raise LLMContextOverflow()


async def test_a_prompt_that_did_not_fit_the_models_window_stops_the_check_with_a_sentence(
    writer: Browser, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = await started(writer, check_runtime, article())
    client = _Overfull()
    serve(monkeypatch, client)

    job = await check(check_runtime, run, "open")

    sentence = "The check stopped: The prompt did not fit the model's context window."
    assert (job.status, job.error_message) == (JobStatus.FAILED, sentence)
    assert run.claims()["check"]["last"]["error"] == sentence
    assert run.state() == "unchecked"


async def test_a_check_that_is_interrupted_closes_its_operation_and_is_handed_back(
    writer: Browser, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = await started(writer, check_runtime, article())
    serve(monkeypatch, _Cancelled())
    asked = ask(run)

    with pytest.raises(asyncio.CancelledError):
        await checking_worker(check_runtime).run_until_idle()

    with check_runtime.read_transaction() as session:
        (operation,) = session.scalars(select(Operation)).all()
        job = session.get_one(Job, asked.json()["job_id"])
    assert (operation.status, operation.error) == (OperationStatus.FAILED, "Cancelled")
    assert operation.completed_at is not None
    assert job.status is JobStatus.PENDING


async def test_the_endpoint_is_resolved_and_the_client_built_after_the_snapshot_transaction_ended(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    run = await started(writer, check_runtime, article())
    nothing_new(model)
    answer(model, supports("C1"))
    asked = ask(run)
    seen: list[str] = []
    real = Runtime.read_transaction

    @contextmanager
    def reading(self: Runtime) -> Iterator[Session]:
        seen.append("read transaction opened")
        with real(self) as session:
            yield session
        seen.append("read transaction closed")

    def build(api_type: object, **settings: object) -> FakeLLMClient:
        seen.append("client built")
        return model

    monkeypatch.setattr(Runtime, "read_transaction", reading)
    monkeypatch.setattr("groundscribe.connections.targets.build_client", build)

    await checking_worker(check_runtime).run_until_idle()

    assert seen[:3] == ["read transaction opened", "read transaction closed", "client built"]
    with check_runtime.read_transaction() as session:
        assert session.get_one(Job, asked.json()["job_id"]).status is JobStatus.SUCCEEDED


async def test_an_open_check_does_not_judge_again_a_claim_nothing_has_changed_for(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run = await started(writer, check_runtime, article())
    answer(model, verdict("C1"))
    await check(check_runtime, run, "open")
    assert run.state() == "unsupported"
    asked_so_far = len(model.received_requests)

    job = await check(check_runtime, run, "open")

    assert (job.result["checked"], len(model.received_requests)) == (0, asked_so_far)
    assert run.state() == "unsupported"


KEY = "sk-audit-Zq7+Kx/9f3a7c1e5b2d4086"


async def test_the_key_is_in_no_job_event_record_or_log_even_when_the_endpoint_quotes_it(
    writer: Browser,
    check_runtime: Runtime,
    captured: Captured,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    saved(writer, api_key=KEY)
    run = Article(writer, check_runtime, article())
    await add_source(run)
    endpoint = Clients(refusing(401, f"Refused {KEY}"))
    monkeypatch.setattr("groundscribe.connections.targets.build_client", endpoint)

    job = await check(check_runtime, run, "open")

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


async def test_an_endpoint_the_installation_does_not_allow_stops_the_check_with_a_sentence(
    writer: Browser, check_runtime: Runtime, monkeypatch: pytest.MonkeyPatch
) -> None:
    saved(writer, api_type="ollama", base_url="http://127.0.0.1:11434", api_key=None)
    run = Article(writer, check_runtime, article())
    await add_source(run)
    monkeypatch.setenv(MODEL_ENDPOINTS_ENV, "public")

    job = await check(check_runtime, run, "open")

    assert job.status is JobStatus.FAILED
    assert (job.error_message or "").startswith("The check stopped: ")
    assert "public internet" in (job.error_message or "")
    assert run.state() == "unchecked"


async def test_a_check_with_no_owner_is_dropped(check_runtime: Runtime) -> None:
    with check_runtime.transaction() as session:
        job = JobQueue(session).enqueue(
            kind="check_claims", payload={"scope": "all", "claim_ids": []}
        )

    await checking_worker(check_runtime).run_until_idle()

    with check_runtime.read_transaction() as session:
        done = session.get_one(Job, job.id)
    assert (done.status, done.result) == (JobStatus.SUCCEEDED, {"discarded": True})
