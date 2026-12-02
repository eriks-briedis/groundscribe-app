"""Asking for a revision of the whole article over HTTP, reading where it stands, stopping it,
and deciding about it."""

from __future__ import annotations

from typing import Any

import pytest

from account_helpers import Browser, SteppedClock
from claim_helpers import Article
from connection_helpers import saved
from document_helpers import doc, paragraph
from drafting_helpers import ask as ask_for_a_draft
from editing_helpers import FIRST, fix, put
from groundscribe.api.csrf import CSRF_HEADER, MISSING_TOKEN
from groundscribe.app.runtime import Runtime
from groundscribe.comments.enums import CommentStatus
from groundscribe.comments.models import Comment
from groundscribe.drafting.brief import draft_key
from groundscribe.editing.request import edit_key
from groundscribe.jobs.enums import JobStatus
from groundscribe.jobs.queue import JobQueue
from groundscribe.reviewing.keys import review_key
from groundscribe.revising.limits import (
    MAX_NOTES_CHARS,
    MAX_NOTES_PER_REVISION,
    MAX_REVISIONS_PER_MINUTE,
)
from groundscribe.revising.waiting import REVISE_ARTICLE, revision_key
from revision_helpers import (
    ARTICLE_MARKDOWN,
    NOTE_ONE,
    NOTE_THREE,
    NOTE_TWO,
    article_document,
    article_with_notes,
    ask,
    comment_rows,
    decide,
    job_of,
    notes_of,
    put_note,
    revise,
    revising_worker,
    revision_jobs,
    say,
    state,
    status_of,
    stop,
)
from streaming_helpers import StreamingClient
from trace_helpers import user_id

CONNECT_FIRST = {"detail": "Add a model connection in Settings first.", "field": "connection"}
BUSY = {"detail": "Something is still being written for this article. Wait for it or stop it."}


def _set_status(check_runtime: Runtime, run: Article, note_id: str, status: CommentStatus) -> None:
    with check_runtime.transaction() as session:
        session.get_one(Comment, (run.id, note_id)).status = status


# ---------------------------------------------------------------- asking


async def test_a_revision_is_queued_for_the_owner_and_the_article_and_answers_with_its_job(
    writer: Browser, check_runtime: Runtime
) -> None:
    run = await article_with_notes(writer, check_runtime, NOTE_ONE, NOTE_TWO)

    response = ask(run)

    assert response.status_code == 202
    assert set(response.json()) == {"job_id"}
    (job,) = revision_jobs(check_runtime, run.id)
    me = writer.user()
    assert me is not None
    assert (job.id, job.kind, job.status) == (
        response.json()["job_id"],
        REVISE_ARTICLE,
        JobStatus.PENDING,
    )
    assert (job.user_id, job.project_id, job.article_id, job.dedupe_key) == (
        me["id"],
        run.project_id,
        run.id,
        f"revision:{run.id}",
    )
    assert job.payload == {"comment_ids": [NOTE_ONE, NOTE_TWO]}
    assert writer.get(f"/jobs/{job.id}").json()["status"] == "pending"
    assert state(run)["running_job_id"] == job.id


async def test_without_ids_every_note_that_is_waiting_is_answered_and_nothing_else(
    writer: Browser, check_runtime: Runtime
) -> None:
    run = await article_with_notes(writer, check_runtime, NOTE_ONE, NOTE_TWO, NOTE_THREE)
    put(run, FIRST)
    _set_status(check_runtime, run, NOTE_TWO, CommentStatus.APPLIED)

    assert ask(run).status_code == 202

    (job,) = revision_jobs(check_runtime, run.id)
    assert job.payload == {"comment_ids": [NOTE_ONE, NOTE_THREE]}


async def test_named_notes_are_answered_oldest_first_once_each(
    writer: Browser, check_runtime: Runtime
) -> None:
    run = await article_with_notes(writer, check_runtime, NOTE_ONE, NOTE_TWO, NOTE_THREE)

    assert ask(run, [NOTE_THREE, NOTE_ONE, NOTE_THREE]).status_code == 202

    (job,) = revision_jobs(check_runtime, run.id)
    assert job.payload == {"comment_ids": [NOTE_THREE, NOTE_ONE]}


@pytest.mark.parametrize("which", ["unknown", "a comment on a passage", "answered", "mixed"])
async def test_a_named_note_that_is_not_waiting_for_a_revision_is_refused(
    writer: Browser, check_runtime: Runtime, which: str
) -> None:
    run = await article_with_notes(writer, check_runtime, NOTE_ONE, NOTE_TWO)
    put(run, FIRST)
    _set_status(check_runtime, run, NOTE_TWO, CommentStatus.APPLIED)
    named = {
        "unknown": ["00000000-0000-4000-8000-00000000ffff"],
        "a comment on a passage": [FIRST],
        "answered": [NOTE_TWO],
        "mixed": [NOTE_ONE, NOTE_TWO],
    }[which]

    response = ask(run, named)

    assert (response.status_code, response.json()) == (
        422,
        {
            "detail": (
                "Only notes on the whole article that are waiting for an answer can be revised."
            ),
            "field": "comment_ids",
        },
    )
    assert revision_jobs(check_runtime, run.id) == []


async def test_without_a_note_waiting_there_is_nothing_to_revise_the_article_for(
    writer: Browser, check_runtime: Runtime
) -> None:
    run = await article_with_notes(writer, check_runtime, NOTE_ONE)
    put(run, FIRST)
    _set_status(check_runtime, run, NOTE_ONE, CommentStatus.APPLIED)

    refused = [ask(run), ask(run, [])]

    assert [(r.status_code, r.json()) for r in refused] == [
        (422, {"detail": "There are no notes on the whole article."})
    ] * 2


async def test_an_article_without_text_has_nothing_to_revise(
    writer: Browser, check_runtime: Runtime
) -> None:
    run = await article_with_notes(writer, check_runtime, document=doc(paragraph(1)))

    response = ask(run)

    assert (response.status_code, response.json()) == (
        422,
        {"detail": "There is nothing to revise yet."},
    )
    assert revision_jobs(check_runtime, run.id) == []


def test_without_a_model_connection_the_writer_is_sent_to_settings(
    writer: Browser, check_runtime: Runtime
) -> None:
    run = Article(writer, check_runtime, article_document())
    put_note(run)

    response = ask(run)

    assert (response.status_code, response.json()) == (409, CONNECT_FIRST)
    assert revision_jobs(check_runtime, run.id) == []


async def test_a_revision_already_waiting_or_running_is_not_started_twice(
    writer: Browser, check_runtime: Runtime
) -> None:
    run = await article_with_notes(writer, check_runtime, NOTE_ONE, NOTE_TWO)
    first = ask(run, [NOTE_ONE])
    assert first.status_code == 202

    again = ask(run, [NOTE_TWO])

    assert (again.status_code, again.json()) == (409, BUSY)
    assert len(revision_jobs(check_runtime, run.id)) == 1


async def test_nothing_is_started_while_a_draft_or_a_run_of_edits_is_being_written(
    writer: Browser, check_runtime: Runtime
) -> None:
    run = await article_with_notes(writer, check_runtime)
    put(run, FIRST)
    assert fix(run).status_code == 202

    during_edits = ask(run)
    assert writer.delete(f"{run.path}/comments/fix").status_code == 204
    assert ask_for_a_draft(writer, run.project, pointers="Why").status_code == 202
    during_a_draft = ask(run)

    assert [(r.status_code, r.json()) for r in (during_edits, during_a_draft)] == [(409, BUSY)] * 2
    assert revision_jobs(check_runtime, run.id) == []


async def test_a_stopped_revision_leaves_room_for_another(
    writer: Browser, check_runtime: Runtime
) -> None:
    run = await article_with_notes(writer, check_runtime)
    assert ask(run).status_code == 202
    assert stop(run).status_code == 204

    assert ask(run).status_code == 202


async def test_one_revision_at_a_time_is_per_article(
    writer: Browser, check_runtime: Runtime
) -> None:
    run = await article_with_notes(writer, check_runtime)
    other = Article(writer, check_runtime, article_document(), beside=run)
    put_note(other)

    assert ask(run).status_code == 202
    assert ask(other).status_code == 202
    assert [job.dedupe_key for job in revision_jobs(check_runtime, other.id)] == [
        revision_key(other.id)
    ]


async def test_a_revision_is_accepted_while_the_sibling_article_has_other_work_waiting(
    writer: Browser, check_runtime: Runtime
) -> None:
    run = await article_with_notes(writer, check_runtime)
    sibling = Article(writer, check_runtime, article_document(), beside=run)
    put_note(sibling)
    with check_runtime.transaction() as session:
        for kind, key in (
            ("draft_article", draft_key(sibling.id)),
            ("review_article", review_key(sibling.id)),
            ("propose_edits", edit_key(sibling.id)),
        ):
            JobQueue(session).enqueue(
                kind=kind,
                user_id=user_id(writer),
                project_id=run.project_id,
                article_id=sibling.id,
                dedupe_key=key,
            )

    assert ask(run).status_code == 202
    assert ask(sibling).status_code == 409


async def test_there_are_at_most_five_requests_for_one_article_in_a_minute(
    writer: Browser, check_runtime: Runtime, clock: SteppedClock
) -> None:
    run = await article_with_notes(writer, check_runtime)
    for _ in range(MAX_REVISIONS_PER_MINUTE):
        assert ask(run).status_code == 202
        assert stop(run).status_code == 204
        clock.advance(seconds=5)

    refused = ask(run)

    assert MAX_REVISIONS_PER_MINUTE == 5
    assert (refused.status_code, refused.headers["Retry-After"]) == (429, "35")
    assert refused.json() == {
        "detail": "Too many revisions in a short time. Wait a moment and try again."
    }
    assert len(revision_jobs(check_runtime, run.id)) == MAX_REVISIONS_PER_MINUTE
    clock.advance(seconds=36)
    assert ask(run).status_code == 202


async def test_more_notes_than_one_revision_can_answer_are_refused_when_named_and_cut_when_not(
    writer: Browser, check_runtime: Runtime
) -> None:
    ids = [f"00000000-0000-4000-9000-{number:012d}" for number in range(MAX_NOTES_PER_REVISION + 3)]
    run = await article_with_notes(writer, check_runtime, *ids)

    named = ask(run, ids)
    unnamed = ask(run)

    assert (named.status_code, named.json()["field"]) == (422, "comment_ids")
    assert unnamed.status_code == 202
    (job,) = revision_jobs(check_runtime, run.id)
    assert job.payload == {"comment_ids": ids[:MAX_NOTES_PER_REVISION]}


async def test_notes_are_taken_while_their_words_fit_in_one_request(
    writer: Browser, check_runtime: Runtime
) -> None:
    run = Article(writer, check_runtime, article_document())
    saved(writer)
    words = "x" * 2_000
    ids = [f"00000000-0000-4000-9000-{number:012d}" for number in range(10)]
    for note_id in ids:
        assert put_note(run, note_id, words).status_code == 201

    assert ask(run).status_code == 202

    (job,) = revision_jobs(check_runtime, run.id)
    assert len(job.payload["comment_ids"]) == MAX_NOTES_CHARS // 2_000 == 8


# ---------------------------------------------------------------- a revision that waits


async def test_a_new_request_discards_the_revision_that_waits_and_its_notes_wait_again(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    run = await article_with_notes(writer, check_runtime, NOTE_ONE, NOTE_TWO)
    say(drafter)
    first = await revise(check_runtime, run, [NOTE_ONE])
    assert (status_of(run, NOTE_ONE), status_of(run, NOTE_TWO)) == ("proposed", "pending")
    assert state(run)["waiting"]["job_id"] == first.id

    response = ask(run, [NOTE_TWO])

    assert response.status_code == 202
    assert (status_of(run, NOTE_ONE), status_of(run, NOTE_TWO)) == ("pending", "pending")
    assert state(run)["waiting"] is None
    assert job_of(check_runtime, first.id).result["decision"] == "discarded"
    assert job_of(check_runtime, response.json()["job_id"]).payload == {"comment_ids": [NOTE_TWO]}


async def test_a_new_request_without_ids_takes_the_notes_of_the_revision_it_discards(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    run = await article_with_notes(writer, check_runtime, NOTE_ONE, NOTE_TWO)
    say(drafter)
    await revise(check_runtime, run)

    response = ask(run)

    assert response.status_code == 202
    assert job_of(check_runtime, response.json()["job_id"]).payload == {
        "comment_ids": [NOTE_ONE, NOTE_TWO]
    }


async def test_a_request_that_is_refused_leaves_the_revision_that_waits_as_it_was(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    run = await article_with_notes(writer, check_runtime)
    say(drafter)
    first = await revise(check_runtime, run)

    refused = ask(run, ["00000000-0000-4000-8000-00000000ffff"])

    assert refused.status_code == 422
    assert state(run)["waiting"]["job_id"] == first.id
    assert status_of(run) == "proposed"


async def test_a_note_left_proposed_by_a_run_that_never_finished_is_waiting_again_for_the_next(
    writer: Browser, check_runtime: Runtime
) -> None:
    run = await article_with_notes(writer, check_runtime)
    _set_status(check_runtime, run, NOTE_ONE, CommentStatus.PROPOSED)

    assert ask(run).status_code == 202

    assert status_of(run) == "pending"


# ---------------------------------------------------------------- reading where it stands


async def test_a_new_article_has_no_revision(writer: Browser, check_runtime: Runtime) -> None:
    run = Article(writer, check_runtime, article_document())

    assert state(run) == {"running_job_id": None, "waiting": None, "last": None}


async def test_the_revision_that_waits_is_given_whole_with_what_the_writer_needs_to_decide(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    run = await article_with_notes(writer, check_runtime, NOTE_ONE, NOTE_TWO)
    say(drafter)
    job = await revise(check_runtime, run)

    shown = state(run)

    assert shown["running_job_id"] is None
    assert shown["waiting"] == {
        "job_id": job.id,
        "comment_ids": [NOTE_ONE, NOTE_TWO],
        "markdown": job.result["markdown"],
        "words": job.result["words"],
        "note": "I moved the line about the reranker to the top.",
        "unverified_figures": [],
        "revision_ordinal": 1,
        "sources_used": 1,
        "sources_cut": False,
        "finished_at": shown["last"]["finished_at"],
    }
    assert shown["last"] == {
        "job_id": job.id,
        "status": "succeeded",
        "finished_at": shown["last"]["finished_at"],
        "error": None,
    }
    assert shown["waiting"]["markdown"].startswith(
        "# Notes on a failed retrieval eval\n\nThe reranker"
    )


async def test_a_failed_run_says_why_and_leaves_nothing_waiting(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    run = await article_with_notes(writer, check_runtime)
    say(drafter, ARTICLE_MARKDOWN)

    job = await revise(check_runtime, run)

    shown = state(run)
    assert (shown["waiting"], shown["last"]["status"], shown["last"]["job_id"]) == (
        None,
        "failed",
        job.id,
    )
    assert shown["last"]["error"] == "The model proposed no change. Reword the notes and try again."


async def test_a_stopped_run_is_the_last_that_ended_as_cancelled(
    writer: Browser, check_runtime: Runtime
) -> None:
    run = await article_with_notes(writer, check_runtime)
    job_id = ask(run).json()["job_id"]
    stop(run)

    shown = state(run)

    assert (shown["running_job_id"], shown["waiting"]) == (None, None)
    assert (shown["last"]["job_id"], shown["last"]["status"], shown["last"]["error"]) == (
        job_id,
        "cancelled",
        None,
    )


async def test_the_last_is_the_newest_run_that_ended_whatever_became_of_it(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient, clock: SteppedClock
) -> None:
    run = await article_with_notes(writer, check_runtime)
    say(drafter, ARTICLE_MARKDOWN)
    await revise(check_runtime, run)
    clock.advance(seconds=1)
    say(drafter)

    newest = await revise(check_runtime, run)

    assert state(run)["last"]["job_id"] == newest.id
    assert state(run)["last"]["status"] == "succeeded"


# ---------------------------------------------------------------- stopping


async def test_a_revision_that_is_waiting_to_run_is_cancelled_and_never_runs(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    run = await article_with_notes(writer, check_runtime)
    asked = ask(run).json()["job_id"]

    response = stop(run)
    await revising_worker(check_runtime).run_until_idle()

    assert (response.status_code, response.content) == (204, b"")
    assert job_of(check_runtime, asked).status is JobStatus.CANCELLED
    assert drafter.streams == [] and drafter.received_requests == ()
    assert state(run)["running_job_id"] is None


async def test_stopping_when_nothing_runs_is_not_an_error_and_keeps_what_waits(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    run = await article_with_notes(writer, check_runtime)
    assert stop(run).status_code == 204
    say(drafter)
    job = await revise(check_runtime, run)

    assert stop(run).status_code == 204

    assert state(run)["waiting"]["job_id"] == job.id
    assert status_of(run) == "proposed"


async def test_a_note_a_stopped_run_had_already_marked_is_waiting_again(
    writer: Browser, check_runtime: Runtime
) -> None:
    """The run recorded its answer, and was stopped before the worker could finish the job."""
    run = await article_with_notes(writer, check_runtime)
    assert ask(run).status_code == 202
    _set_status(check_runtime, run, NOTE_ONE, CommentStatus.PROPOSED)

    assert stop(run).status_code == 204

    assert status_of(run) == "pending"


# ---------------------------------------------------------------- deciding


async def test_using_the_revision_applies_its_notes_and_clears_it(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    run = await article_with_notes(writer, check_runtime, NOTE_ONE, NOTE_TWO, NOTE_THREE)
    say(drafter)
    job = await revise(check_runtime, run, [NOTE_ONE, NOTE_TWO])

    response = decide(run, job.id, "accepted")

    assert response.status_code == 200
    body: dict[str, Any] = response.json()
    assert set(body) == {"comments", "proposals", "run"}
    assert {item["id"]: item["status"] for item in body["comments"]} == {
        NOTE_ONE: "applied",
        NOTE_TWO: "applied",
        NOTE_THREE: "pending",
    }
    assert body["comments"] == list(notes_of(run).values())
    assert state(run)["waiting"] is None
    assert state(run)["last"]["status"] == "succeeded"
    assert job_of(check_runtime, job.id).result["decision"] == "accepted"


async def test_discarding_the_revision_makes_its_notes_wait_again(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    run = await article_with_notes(writer, check_runtime, NOTE_ONE, NOTE_TWO)
    say(drafter)
    job = await revise(check_runtime, run)

    response = decide(run, job.id, "discarded")

    assert response.status_code == 200
    assert {item["id"]: item["status"] for item in response.json()["comments"]} == {
        NOTE_ONE: "pending",
        NOTE_TWO: "pending",
    }
    assert state(run)["waiting"] is None
    assert ask(run).status_code == 202


@pytest.mark.parametrize("decision", ["accepted", "discarded"])
async def test_a_revision_is_decided_once(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient, decision: str
) -> None:
    run = await article_with_notes(writer, check_runtime)
    say(drafter)
    job = await revise(check_runtime, run)
    assert decide(run, job.id, decision).status_code == 200

    again = decide(run, job.id, "accepted")

    assert (again.status_code, again.json()) == (
        409,
        {"detail": "That revision is no longer waiting."},
    )
    assert status_of(run) == ("applied" if decision == "accepted" else "pending")


async def test_a_decision_about_another_job_or_none_is_refused(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    run = await article_with_notes(writer, check_runtime)
    nothing = decide(run, "no-such-job", "accepted")
    say(drafter)
    job = await revise(check_runtime, run)

    wrong = decide(run, "no-such-job", "accepted")
    running = ask(run)

    assert [(r.status_code, r.json()) for r in (nothing, wrong)] == [
        (409, {"detail": "That revision is no longer waiting."})
    ] * 2
    assert running.status_code == 202
    assert decide(run, job.id, "accepted").status_code == 409
    assert status_of(run) == "pending"


async def test_a_decision_must_be_one_of_the_two(writer: Browser, check_runtime: Runtime) -> None:
    run = await article_with_notes(writer, check_runtime)

    response = decide(run, "x", "maybe")

    assert response.status_code == 422


async def test_rewording_a_note_a_revision_answers_discards_the_revision(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    run = await article_with_notes(writer, check_runtime, NOTE_ONE, NOTE_TWO)
    say(drafter)
    job = await revise(check_runtime, run)

    assert put_note(run, NOTE_TWO, body="Other words.").status_code == 200

    assert state(run)["waiting"] is None
    assert (status_of(run, NOTE_ONE), status_of(run, NOTE_TWO)) == ("pending", "pending")
    assert decide(run, job.id, "accepted").status_code == 409


async def test_rewording_a_note_with_the_same_words_keeps_the_revision(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    run = await article_with_notes(writer, check_runtime)
    say(drafter)
    await revise(check_runtime, run)

    assert put_note(run).status_code == 200

    assert state(run)["waiting"] is not None
    assert status_of(run) == "proposed"


async def test_removing_a_note_a_revision_answers_discards_the_revision(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    run = await article_with_notes(writer, check_runtime, NOTE_ONE, NOTE_TWO)
    say(drafter)
    await revise(check_runtime, run)

    assert writer.delete(f"{run.path}/comments/{NOTE_ONE}").status_code == 204

    assert state(run)["waiting"] is None
    assert set(comment_rows(check_runtime, run.id)) == {NOTE_TWO}
    assert status_of(run, NOTE_TWO) == "pending"


async def test_changing_a_note_no_revision_answers_leaves_the_revision_that_waits(
    writer: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    run = await article_with_notes(writer, check_runtime, NOTE_ONE, NOTE_TWO)
    say(drafter)
    await revise(check_runtime, run, [NOTE_ONE])

    assert put_note(run, NOTE_TWO, body="Other words.").status_code == 200
    assert writer.delete(f"{run.path}/comments/{NOTE_TWO}").status_code == 204

    assert state(run)["waiting"]["comment_ids"] == [NOTE_ONE]
    assert status_of(run, NOTE_ONE) == "proposed"


# ---------------------------------------------------------------- who may


async def test_somebody_elses_article_is_not_found(
    writer: Browser, writer2: Browser, check_runtime: Runtime, drafter: StreamingClient
) -> None:
    run = await article_with_notes(writer, check_runtime)
    say(drafter)
    job = await revise(check_runtime, run)
    url = f"{run.path}/revision"
    refused: list[Any] = [
        writer2.get(url),
        writer2.post(url, json={"comment_ids": None}),
        writer2.delete(url),
        writer2.post(f"{url}/decision", json={"job_id": job.id, "decision": "accepted"}),
    ]

    assert [(r.status_code, r.json()) for r in refused] == [
        (404, {"detail": "No such project."})
    ] * 4
    assert status_of(run) == "proposed"
    assert state(run)["waiting"]["job_id"] == job.id


def test_signing_in_is_needed(browser: Browser) -> None:
    assert browser.get("/projects/anything/articles/anything/revision").status_code == 401


@pytest.mark.parametrize(
    ("method", "tail", "body"),
    [
        ("POST", "revision", {"comment_ids": None}),
        ("DELETE", "revision", None),
        ("POST", "revision/decision", {"job_id": "x", "decision": "accepted"}),
    ],
)
async def test_a_change_without_the_forgery_token_is_refused_and_changes_nothing(
    writer: Browser, check_runtime: Runtime, method: str, tail: str, body: dict[str, Any] | None
) -> None:
    run = await article_with_notes(writer, check_runtime)
    writer.csrf_token()

    response = writer.http.request(method, f"{run.path}/{tail}", json=body)

    assert (response.status_code, response.json()) == (403, {"detail": MISSING_TOKEN})
    assert revision_jobs(check_runtime, run.id) == []
    assert CSRF_HEADER not in response.request.headers


async def test_a_malformed_body_is_a_422_that_does_not_echo_it(
    writer: Browser, check_runtime: Runtime
) -> None:
    run = await article_with_notes(writer, check_runtime)

    response = writer.post(f"{run.path}/revision", json={"comment_ids": 7})

    assert response.status_code == 422
    assert "detail" in response.json() and "7" not in response.text.replace("comment_ids", "")
