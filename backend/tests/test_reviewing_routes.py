"""Asking for a review over HTTP, reading where it stands, stopping it, and deciding its notes."""

from __future__ import annotations

from typing import Any

import pytest

from account_helpers import Browser, SteppedClock
from claim_helpers import Article
from document_helpers import doc, heading, paragraph
from drafting_helpers import ask as ask_for_a_draft
from editing_helpers import FIRST, fix, put
from groundscribe.api.csrf import CSRF_HEADER, MISSING_TOKEN
from groundscribe.app.runtime import Runtime
from groundscribe.jobs.enums import JobStatus
from groundscribe.llm.fake import FakeLLMClient
from groundscribe.reviewing.limits import MAX_BRIEF_CHARS, MAX_REVIEWS_PER_MINUTE
from groundscribe.reviewing.request import REVIEW_ARTICLE
from review_helpers import (
    CLOSING,
    INTRO,
    SECOND,
    article_to_review,
    ask,
    decide,
    job_of,
    note,
    review_jobs,
    run_review,
    say,
    state,
    stop,
    url,
)
from revision_helpers import ask as ask_for_a_revision
from revision_helpers import put_note

CONNECT_FIRST = {"detail": "Add a model connection in Settings first.", "field": "connection"}
BUSY = {"detail": "Something is still being written for this article. Wait for it or stop it."}
UNDER_WAY = {"detail": "A review of this article is already under way. Wait for it or stop it."}
COMMENT = "00000000-0000-4000-8000-0000000000c1"
NO_SUCH_NOTE = {"detail": "No such note."}


async def _reviewed(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> tuple[Article, list[dict[str, Any]]]:
    """An article that was reviewed: a note on a passage, one on another, and one on the whole."""
    run = article_to_review(writer, check_runtime)
    say(
        model,
        note("clarity", "Say what multi-hop means.", SECOND),
        note("style", "Tighten the closing line.", CLOSING),
        note("structure", "Lead with the failures.", None),
    )
    await run_review(check_runtime, run)
    return run, state(run)["review"]["notes"]


def _comment(
    run: Article, comment_id: str = COMMENT, body: str = "Say what multi-hop means."
) -> None:
    made = run.browser.put(
        f"{run.path}/comments/{comment_id}",
        json={"body": "Say what multi-hop means.", "quote": SECOND},
    )
    assert made.status_code == 201, made.text


# ---------------------------------------------------------------- asking


async def test_a_review_is_queued_for_the_owner_and_the_article_and_answers_with_its_job(
    writer: Browser, check_runtime: Runtime
) -> None:
    run = article_to_review(writer, check_runtime)

    response = ask(run)

    assert response.status_code == 202
    assert set(response.json()) == {"job_id"}
    (job,) = review_jobs(check_runtime, run.id)
    me = writer.user()
    assert me is not None
    assert (job.id, job.kind, job.status) == (
        response.json()["job_id"],
        REVIEW_ARTICLE,
        JobStatus.PENDING,
    )
    assert (job.user_id, job.project_id, job.article_id, job.dedupe_key) == (
        me["id"],
        run.project_id,
        run.id,
        f"review:{run.id}",
    )
    assert job.payload == {"brief": None, "fresh": False}
    assert writer.get(f"/jobs/{job.id}").json()["status"] == "pending"
    assert state(run) == {"brief": None, "running": {"job_id": job.id}, "review": None}


async def test_an_article_without_text_has_nothing_to_review(
    writer: Browser, check_runtime: Runtime
) -> None:
    run = article_to_review(writer, check_runtime, doc(paragraph(1)))

    response = ask(run)

    assert (response.status_code, response.json()) == (
        422,
        {"detail": "There is nothing to review yet."},
    )
    assert review_jobs(check_runtime, run.id) == []


def test_without_a_model_connection_the_writer_is_sent_to_settings(
    writer: Browser, check_runtime: Runtime
) -> None:
    run = Article(writer, check_runtime, doc(heading(1, "A title"), paragraph(2, "Some words.")))

    response = ask(run)

    assert (response.status_code, response.json()) == (409, CONNECT_FIRST)
    assert review_jobs(check_runtime, run.id) == []


async def test_a_review_already_waiting_or_running_is_not_started_twice(
    writer: Browser, check_runtime: Runtime
) -> None:
    run = article_to_review(writer, check_runtime)
    assert ask(run).status_code == 202

    again = ask(run, brief="for engineers")

    assert (again.status_code, again.json()) == (409, UNDER_WAY)
    assert len(review_jobs(check_runtime, run.id)) == 1
    assert state(run)["brief"] is None


async def test_nothing_is_started_while_a_draft_a_revision_or_a_run_of_edits_is_being_written(
    writer: Browser, check_runtime: Runtime
) -> None:
    run = article_to_review(writer, check_runtime)
    put(run, FIRST)
    assert fix(run).status_code == 202
    during_edits = ask(run)
    assert writer.delete(f"{run.path}/comments/fix").status_code == 204
    assert ask_for_a_draft(writer, run.project, pointers="Why").status_code == 202
    during_a_draft = ask(run)
    assert writer.delete(f"{run.path}/draft").status_code == 204
    assert put_note(run).status_code == 201
    assert ask_for_a_revision(run).status_code == 202
    during_a_revision = ask(run, brief="for engineers")

    assert [
        (r.status_code, r.json()) for r in (during_edits, during_a_draft, during_a_revision)
    ] == [(409, BUSY)] * 3
    assert review_jobs(check_runtime, run.id) == []
    assert state(run)["brief"] is None


async def test_nothing_is_written_for_the_article_while_a_review_is_being_written(
    writer: Browser, check_runtime: Runtime
) -> None:
    run = article_to_review(writer, check_runtime)
    put(run, FIRST)
    assert put_note(run).status_code == 201
    assert ask(run).status_code == 202

    during_a_review = [
        fix(run),
        ask_for_a_draft(writer, run.project, pointers="Why"),
        ask_for_a_revision(run),
    ]

    assert [(r.status_code, r.json()) for r in during_a_review] == [(409, BUSY)] * 3
    assert stop(run).status_code == 204
    assert ask_for_a_draft(writer, run.project, pointers="Why").status_code == 202
    assert writer.delete(f"{run.path}/draft").status_code == 204
    assert ask_for_a_revision(run).status_code == 202
    assert writer.delete(f"{run.path}/revision").status_code == 204
    assert fix(run).status_code == 202


async def test_a_draft_that_is_already_waiting_is_still_handed_back_after_a_review_was_refused(
    writer: Browser, check_runtime: Runtime
) -> None:
    run = article_to_review(writer, check_runtime)
    first = ask_for_a_draft(writer, run.project, pointers="Why")
    assert first.status_code == 202
    assert ask(run).status_code == 409

    again = ask_for_a_draft(writer, run.project, pointers="Why")

    assert (again.status_code, again.json()) == (202, first.json())


async def test_a_stopped_review_leaves_room_for_another(
    writer: Browser, check_runtime: Runtime
) -> None:
    run = article_to_review(writer, check_runtime)
    assert ask(run).status_code == 202
    assert stop(run).status_code == 204

    assert ask(run).status_code == 202


async def test_one_review_at_a_time_is_per_article(writer: Browser, check_runtime: Runtime) -> None:
    run = article_to_review(writer, check_runtime)
    other = Article(
        writer, check_runtime, doc(heading(1, "Other"), paragraph(2, "Other words.")), beside=run
    )

    assert ask(run).status_code == 202
    assert ask(other).status_code == 202


async def test_there_are_at_most_five_requests_for_one_article_in_a_minute(
    writer: Browser, check_runtime: Runtime, clock: SteppedClock
) -> None:
    run = article_to_review(writer, check_runtime)
    for _ in range(MAX_REVIEWS_PER_MINUTE):
        assert ask(run).status_code == 202
        assert stop(run).status_code == 204
        clock.advance(seconds=5)

    refused = ask(run, brief="for engineers")

    assert MAX_REVIEWS_PER_MINUTE == 5
    assert (refused.status_code, refused.headers["Retry-After"]) == (429, "35")
    assert refused.json() == {
        "detail": "Too many reviews in a short time. Wait a moment and try again."
    }
    assert len(review_jobs(check_runtime, run.id)) == MAX_REVIEWS_PER_MINUTE
    assert state(run)["brief"] is None
    clock.advance(seconds=36)
    assert ask(run).status_code == 202


# ---------------------------------------------------------------- the writer's line


async def test_the_line_is_kept_on_one_line_for_the_next_review(
    writer: Browser, check_runtime: Runtime
) -> None:
    run = article_to_review(writer, check_runtime)

    assert ask(run, brief="  for engineers,\n  be strict   about length ").status_code == 202

    (job,) = review_jobs(check_runtime, run.id)
    assert job.payload == {"brief": "for engineers, be strict about length", "fresh": False}
    assert state(run)["brief"] == "for engineers, be strict about length"


async def test_a_request_without_a_line_or_with_a_null_one_keeps_the_line_there_is(
    writer: Browser, check_runtime: Runtime
) -> None:
    run = article_to_review(writer, check_runtime)
    assert ask(run, brief="for engineers").status_code == 202
    assert stop(run).status_code == 204

    assert ask(run).status_code == 202
    assert stop(run).status_code == 204
    assert ask(run, brief=None).status_code == 202

    assert [job.payload for job in review_jobs(check_runtime, run.id)] == [
        {"brief": "for engineers", "fresh": False}
    ] * 3
    assert state(run)["brief"] == "for engineers"


async def test_an_empty_line_clears_the_one_there_is(
    writer: Browser, check_runtime: Runtime
) -> None:
    run = article_to_review(writer, check_runtime)
    assert ask(run, brief="for engineers").status_code == 202
    assert stop(run).status_code == 204

    asked = ask(run, brief="   ")

    assert asked.status_code == 202
    assert job_of(check_runtime, asked.json()["job_id"]).payload == {"brief": None, "fresh": False}
    assert state(run)["brief"] is None


async def test_a_line_over_the_limit_is_refused_and_the_one_there_is_stays(
    writer: Browser, check_runtime: Runtime
) -> None:
    run = article_to_review(writer, check_runtime)
    assert ask(run, brief="for engineers").status_code == 202
    assert stop(run).status_code == 204

    refused = ask(run, brief="x" * (MAX_BRIEF_CHARS + 1))
    kept = ask(run, brief="y" * MAX_BRIEF_CHARS)

    assert (refused.status_code, refused.json()) == (
        422,
        {"detail": "The line for the editor can be up to 500 characters.", "field": "brief"},
    )
    assert kept.status_code == 202
    assert len(review_jobs(check_runtime, run.id)) == 2


async def test_the_line_is_the_articles_own(writer: Browser, check_runtime: Runtime) -> None:
    run = article_to_review(writer, check_runtime)
    other = Article(writer, check_runtime, doc(heading(1, "Other"), paragraph(2, "Other words.")))

    assert ask(run, brief="for engineers").status_code == 202

    assert state(other)["brief"] is None


# ---------------------------------------------------------------- where it stands


async def test_the_state_is_the_line_the_review_that_runs_and_the_latest_that_finished(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run, notes = await _reviewed(writer, check_runtime, model)
    asked = ask(run, brief="for engineers")

    shown = state(run)

    assert shown["brief"] == "for engineers"
    assert shown["running"] == {"job_id": asked.json()["job_id"]}
    assert set(shown["review"]) == {
        "id",
        "round",
        "verdict",
        "summary",
        "brief",
        "revision_ordinal",
        "current_revision_ordinal",
        "created_at",
        "notes",
    }
    assert [set(item) for item in notes] == [
        {"id", "kind", "weight", "body", "scope", "quote", "target", "status", "comment_id"}
    ] * 3


async def test_stopping_a_running_review_keeps_the_review_there_is(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run, notes = await _reviewed(writer, check_runtime, model)
    asked = ask(run)

    assert stop(run).status_code == 204

    assert job_of(check_runtime, asked.json()["job_id"]).status is JobStatus.CANCELLED
    shown = state(run)
    assert shown["running"] is None
    assert shown["review"]["notes"] == notes


def test_stopping_when_nothing_runs_is_not_an_error(
    writer: Browser, check_runtime: Runtime
) -> None:
    run = Article(writer, check_runtime)

    assert stop(run).status_code == 204


# ---------------------------------------------------------------- deciding the notes


async def test_accepting_a_note_stores_the_comment_it_became(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run, notes = await _reviewed(writer, check_runtime, model)
    _comment(run)

    response = decide(run, notes[0]["id"], "accepted", COMMENT)

    assert response.status_code == 200
    assert response.json() == notes[0] | {"status": "accepted", "comment_id": COMMENT}
    assert [(n["status"], n["comment_id"]) for n in state(run)["review"]["notes"]] == [
        ("accepted", COMMENT),
        ("open", None),
        ("open", None),
    ]


async def test_discarding_a_note_names_no_comment(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run, notes = await _reviewed(writer, check_runtime, model)

    response = decide(run, notes[1]["id"], "discarded")

    assert (response.status_code, response.json()["status"]) == (200, "discarded")
    assert response.json()["comment_id"] is None


async def test_a_decided_note_is_reopened_and_forgets_its_comment(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run, notes = await _reviewed(writer, check_runtime, model)
    _comment(run)
    decide(run, notes[0]["id"], "accepted", COMMENT)
    decide(run, notes[1]["id"], "discarded")

    reopened = [decide(run, notes[0]["id"], "reopened"), decide(run, notes[1]["id"], "reopened")]

    assert [r.status_code for r in reopened] == [200, 200]
    assert reopened[0].json() == notes[0]
    assert state(run)["review"]["notes"] == notes


async def test_a_reopened_note_can_be_decided_again(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run, notes = await _reviewed(writer, check_runtime, model)
    decide(run, notes[1]["id"], "discarded")
    decide(run, notes[1]["id"], "reopened")
    _comment(run)

    accepted = decide(run, notes[1]["id"], "accepted", COMMENT)

    assert (accepted.status_code, accepted.json()["status"]) == (200, "accepted")


async def test_an_accepted_note_names_a_comment_of_the_article(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run, notes = await _reviewed(writer, check_runtime, model)
    other = Article(
        writer, check_runtime, doc(heading(1, "Other"), paragraph(2, "Other words.")), beside=run
    )
    _comment(other)

    refused = [
        decide(run, notes[0]["id"], "accepted"),
        decide(run, notes[0]["id"], "accepted", "00000000-0000-4000-8000-00000000ffff"),
        decide(run, notes[0]["id"], "accepted", COMMENT),
    ]

    assert [(r.status_code, r.json()) for r in refused] == [
        (422, {"detail": "Name the comment this note became.", "field": "comment_id"}),
        (422, {"detail": "That comment is not in this article.", "field": "comment_id"}),
        (422, {"detail": "That comment is not in this article.", "field": "comment_id"}),
    ]
    assert state(run)["review"]["notes"] == notes


async def test_only_an_accepted_note_names_a_comment(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run, notes = await _reviewed(writer, check_runtime, model)
    _comment(run)
    decide(run, notes[1]["id"], "discarded")

    refused = [
        decide(run, notes[0]["id"], "discarded", COMMENT),
        decide(run, notes[1]["id"], "reopened", COMMENT),
    ]

    assert [(r.status_code, r.json()) for r in refused] == [
        (422, {"detail": "Only an accepted note names a comment.", "field": "comment_id"})
    ] * 2


async def test_a_note_is_decided_once_until_it_is_reopened(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run, notes = await _reviewed(writer, check_runtime, model)
    _comment(run)
    decide(run, notes[0]["id"], "accepted", COMMENT)
    decide(run, notes[1]["id"], "discarded")

    again = [
        decide(run, notes[0]["id"], "accepted", COMMENT),
        decide(run, notes[0]["id"], "discarded"),
        decide(run, notes[1]["id"], "discarded"),
    ]
    open_one = decide(run, notes[2]["id"], "reopened")

    assert [(r.status_code, r.json()) for r in again] == [
        (409, {"detail": "This note has been decided already."})
    ] * 3
    assert (open_one.status_code, open_one.json()) == (
        409,
        {"detail": "Only a note that was decided can be reopened."},
    )


async def test_a_note_that_is_not_there_is_not_found(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run, notes = await _reviewed(writer, check_runtime, model)
    elsewhere = Article(
        writer, check_runtime, doc(heading(1, "Other"), paragraph(2, "Words.")), beside=run
    )

    refused = [
        decide(run, "no-such-note", "discarded"),
        decide(elsewhere, notes[0]["id"], "discarded"),
    ]

    assert [(r.status_code, r.json()) for r in refused] == [(404, NO_SUCH_NOTE)] * 2
    assert state(run)["review"]["notes"] == notes


async def test_a_note_of_a_review_that_a_newer_one_replaced_is_not_found(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run, notes = await _reviewed(writer, check_runtime, model)
    say(model, note("cut", "Cut the intro.", INTRO))
    await run_review(check_runtime, run)

    response = decide(run, notes[0]["id"], "discarded")

    assert (response.status_code, response.json()) == (404, NO_SUCH_NOTE)


async def test_deciding_a_note_does_not_change_the_comment_or_the_article(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run, notes = await _reviewed(writer, check_runtime, model)
    _comment(run)
    before = writer.get(f"{run.path}/comments").json()

    decide(run, notes[0]["id"], "accepted", COMMENT)

    assert writer.get(f"{run.path}/comments").json() == before
    assert writer.get(f"{run.path}/document").json()["etag"] == run.etag


# ---------------------------------------------------------------- what it never does


async def test_a_review_for_another_user_is_not_found(
    writer: Browser, writer2: Browser, check_runtime: Runtime, model: FakeLLMClient
) -> None:
    run, notes = await _reviewed(writer, check_runtime, model)

    refused = [
        writer2.get(url(run)),
        writer2.post(url(run), json={}),
        writer2.delete(url(run)),
        writer2.post(url(run, "notes", notes[0]["id"], "decision"), json={"decision": "discarded"}),
    ]

    assert [(r.status_code, r.json()) for r in refused] == [
        (404, {"detail": "No such project."})
    ] * 4
    assert state(run)["review"]["notes"] == notes


def test_signing_in_is_needed(browser: Browser) -> None:
    assert browser.get("/projects/anything/articles/anything/review").status_code == 401


@pytest.mark.parametrize(
    ("method", "tail", "body"),
    [
        ("POST", "", {}),
        ("DELETE", "", None),
        ("POST", "/notes/anything/decision", {"decision": "discarded"}),
    ],
)
async def test_a_change_without_the_forgery_token_is_refused_and_changes_nothing(
    writer: Browser, check_runtime: Runtime, method: str, tail: str, body: dict[str, Any] | None
) -> None:
    run = article_to_review(writer, check_runtime)
    writer.csrf_token()

    response = writer.http.request(method, f"{run.path}/review{tail}", json=body)

    assert (response.status_code, response.json()) == (403, {"detail": MISSING_TOKEN})
    assert review_jobs(check_runtime, run.id) == []
    assert CSRF_HEADER not in response.request.headers


@pytest.mark.parametrize(
    ("tail", "body"),
    [
        ("", {"brief": 7}),
        ("", []),
        ("/notes/anything/decision", {"decision": "kept"}),
        ("/notes/anything/decision", {"decision": "accepted", "comment_id": 7}),
    ],
)
async def test_a_malformed_body_is_a_422_that_does_not_echo_it(
    writer: Browser, check_runtime: Runtime, tail: str, body: Any
) -> None:
    run = article_to_review(writer, check_runtime)

    response = writer.post(f"{run.path}/review{tail}", json=body)

    assert response.status_code == 422
    assert "detail" in response.json() and "kept" not in response.text.replace("decision", "")
    assert review_jobs(check_runtime, run.id) == []
