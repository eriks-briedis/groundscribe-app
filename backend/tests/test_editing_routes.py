"""Asking for edits over HTTP, stopping a run, and reading where the run stands."""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import select

from account_helpers import Browser, SteppedClock
from claim_helpers import Article
from connection_helpers import saved
from document_helpers import doc, paragraph
from editing_helpers import (
    FIRST,
    SECOND,
    THIRD,
    comment_url,
    edit_jobs,
    fix,
    listing,
    marked,
    propose,
    put,
)
from groundscribe.app.runtime import Runtime
from groundscribe.comments.enums import CommentStatus
from groundscribe.comments.limits import MAX_COMMENTS_PER_RUN
from groundscribe.comments.models import Comment
from groundscribe.editing.limits import MAX_EDIT_REQUESTS_PER_MINUTE
from groundscribe.editing.request import PROPOSE_EDITS
from groundscribe.jobs.enums import JobStatus
from groundscribe.jobs.models import Job
from groundscribe.jobs.queue import JobQueue
from project_helpers import create_project

CONNECT_FIRST = {"detail": "Add a model connection in Settings first.", "field": "connection"}
NOTHING = {"detail": "There are no pending comments."}


def _article(
    writer: Browser, runtime: Runtime, *ids: str, beside: Article | None = None
) -> Article:
    """An article with a saved connection and a comment made for each of ``ids``, in a project
    of its own or, with ``beside``, in the project of that article."""
    saved(writer)
    run = Article(writer, runtime, marked(*(ids or (FIRST,))), beside=beside)
    for comment_id in ids or (FIRST,):
        assert put(run, comment_id).status_code == 201
    return run


def _set(runtime: Runtime, run: Article, comment_id: str, **fields: Any) -> None:
    with runtime.transaction() as session:
        row = session.get_one(Comment, (run.id, comment_id))
        for name, value in fields.items():
            setattr(row, name, value)


# ---------------------------------------------------------------- asking


def test_edits_are_queued_for_the_owner_and_the_article_and_answer_with_their_job(
    writer: Browser, runtime: Runtime, clock: SteppedClock
) -> None:
    run = _article(writer, runtime, FIRST, SECOND)

    response = fix(run)

    assert response.status_code == 202
    assert set(response.json()) == {"job_id"}
    (job,) = edit_jobs(runtime, run.id)
    me = writer.user()
    assert me is not None
    assert (job.id, job.kind, job.status) == (
        response.json()["job_id"],
        PROPOSE_EDITS,
        JobStatus.PENDING,
    )
    assert (job.user_id, job.project_id, job.article_id, job.dedupe_key) == (
        me["id"],
        run.project_id,
        run.id,
        f"edits:{run.id}",
    )
    assert job.payload == {"comment_ids": [FIRST, SECOND]}
    assert writer.get(f"/jobs/{job.id}").json()["status"] == "pending"
    assert listing(run)["run"] == {"running_job_id": job.id, "last": None}


def test_without_ids_only_the_comments_that_are_waiting_and_in_the_article_are_taken(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime, FIRST, SECOND, THIRD)
    _set(runtime, run, FIRST, status=CommentStatus.PROPOSED)
    _set(runtime, run, SECOND, status=CommentStatus.APPLIED)
    third = "00000000-0000-4000-8000-000000000004"
    put(run, third)
    _set(runtime, run, third, detached_at=runtime.clock())

    assert fix(run).status_code == 202

    assert edit_jobs(runtime, run.id)[0].payload == {"comment_ids": [THIRD]}


def test_named_comments_are_taken_once_each_in_the_order_given(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime, FIRST, SECOND)

    assert fix(run, [SECOND, FIRST, SECOND]).status_code == 202

    assert edit_jobs(runtime, run.id)[0].payload == {"comment_ids": [SECOND, FIRST]}


def test_more_than_fifty_waiting_comments_are_answered_fifty_at_a_time_oldest_first(
    writer: Browser, runtime: Runtime, clock: SteppedClock
) -> None:
    run = _article(writer, runtime)
    ids = [f"00000000-0000-4000-9000-{number:012d}" for number in range(MAX_COMMENTS_PER_RUN + 5)]
    for comment_id in ids:
        clock.advance(seconds=1)
        put(run, comment_id)
    _set(runtime, run, FIRST, status=CommentStatus.APPLIED)

    assert fix(run).status_code == 202

    assert edit_jobs(runtime, run.id)[0].payload == {"comment_ids": ids[:MAX_COMMENTS_PER_RUN]}


def test_fifty_named_comments_may_be_asked_for_and_fifty_one_may_not(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)
    ids = [f"00000000-0000-4000-9000-{number:012d}" for number in range(MAX_COMMENTS_PER_RUN + 1)]
    for comment_id in ids:
        put(run, comment_id)

    refused = fix(run, ids)

    assert (refused.status_code, refused.json()) == (
        422,
        {"detail": "Name up to 50 comments to fix at once.", "field": "comment_ids"},
    )
    assert fix(run, ids[:MAX_COMMENTS_PER_RUN]).status_code == 202


@pytest.mark.parametrize("state", ["unknown", "proposed", "applied", "detached"])
def test_a_named_comment_that_is_not_waiting_in_the_article_is_refused_and_nothing_is_queued(
    writer: Browser, runtime: Runtime, state: str
) -> None:
    run = _article(writer, runtime, FIRST, SECOND)
    if state == "proposed":
        _set(runtime, run, SECOND, status=CommentStatus.PROPOSED)
    if state == "applied":
        _set(runtime, run, SECOND, status=CommentStatus.APPLIED)
    if state == "detached":
        _set(runtime, run, SECOND, detached_at=runtime.clock())
    named = THIRD if state == "unknown" else SECOND

    response = fix(run, [FIRST, named])

    assert (response.status_code, response.json()) == (
        422,
        {
            "detail": "Only comments that are in the article and waiting for an edit can be fixed.",
            "field": "comment_ids",
        },
    )
    assert edit_jobs(runtime, run.id) == []


def test_a_comment_of_another_article_cannot_be_named(writer: Browser, runtime: Runtime) -> None:
    run = _article(writer, runtime)
    other = _article(writer, runtime, SECOND, beside=run)

    assert fix(run, [SECOND]).status_code == 422
    assert fix(other, [SECOND]).status_code == 202


@pytest.mark.parametrize("ids", [None, []])
def test_with_nothing_waiting_there_is_nothing_to_fix(
    writer: Browser, runtime: Runtime, ids: list[str] | None
) -> None:
    saved(writer)
    run = Article(writer, runtime, doc(paragraph(1, "Plain.")))

    response = fix(run, ids)

    assert (response.status_code, response.json()) == (422, NOTHING)
    assert edit_jobs(runtime, run.id) == []


def test_a_request_is_refused_without_a_saved_model_connection(
    writer: Browser, runtime: Runtime
) -> None:
    run = Article(writer, runtime, marked(FIRST))
    put(run)

    response = fix(run)

    assert (response.status_code, response.json()) == (409, CONNECT_FIRST)
    assert edit_jobs(runtime, run.id) == []


def test_a_run_waiting_or_running_refuses_another_request(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime, FIRST, SECOND)
    assert fix(run, [FIRST]).status_code == 202

    waiting = fix(run, [SECOND])

    assert (waiting.status_code, waiting.json()) == (
        409,
        {"detail": "Edits are still being written. Wait for them or stop them."},
    )
    with runtime.transaction() as session:
        JobQueue(session).claim(worker_id="w1")
    assert fix(run, [SECOND]).status_code == 409
    assert len(edit_jobs(runtime, run.id)) == 1


def test_a_run_of_another_article_does_not_get_in_the_way(
    writer: Browser, runtime: Runtime
) -> None:
    busy = _article(writer, runtime)
    other = _article(writer, runtime)
    assert fix(busy).status_code == 202

    assert fix(other).status_code == 202


def test_a_run_of_another_article_of_the_same_project_does_not_get_in_the_way(
    writer: Browser, runtime: Runtime
) -> None:
    busy = _article(writer, runtime)
    sibling = _article(writer, runtime, beside=busy)
    assert fix(busy).status_code == 202

    response = fix(sibling)

    assert (response.status_code, response.json()["job_id"]) == (
        202,
        edit_jobs(runtime, sibling.id)[0].id,
    )
    assert [job.dedupe_key for job in edit_jobs(runtime, sibling.id)] == [f"edits:{sibling.id}"]
    assert len(edit_jobs(runtime, busy.id)) == 1


def test_only_six_requests_a_minute_are_taken_for_one_article(
    writer: Browser, runtime: Runtime, clock: SteppedClock
) -> None:
    run = _article(writer, runtime)
    with runtime.transaction() as session:
        queue = JobQueue(session, clock=clock)
        for _ in range(MAX_EDIT_REQUESTS_PER_MINUTE):
            clock.advance(seconds=5)
            job = queue.enqueue(
                kind=PROPOSE_EDITS, project_id=run.project_id, article_id=run.id, user_id=None
            )
            queue.cancel(job)

    refused = fix(run)

    assert (refused.status_code, refused.headers["Retry-After"]) == (429, "35")
    assert refused.json() == {
        "detail": "Too many requests for edits in a short time. Wait a moment and try again."
    }
    clock.advance(seconds=36)
    assert fix(run).status_code == 202


def test_the_limit_is_per_article(writer: Browser, runtime: Runtime, clock: SteppedClock) -> None:
    busy = _article(writer, runtime)
    other = _article(writer, runtime)
    with runtime.transaction() as session:
        queue = JobQueue(session, clock=clock)
        for _ in range(MAX_EDIT_REQUESTS_PER_MINUTE):
            queue.cancel(
                queue.enqueue(kind=PROPOSE_EDITS, project_id=busy.project_id, article_id=busy.id)
            )

    assert (fix(busy).status_code, fix(other).status_code) == (429, 202)


def test_an_article_that_does_not_exist_is_not_found(writer: Browser, runtime: Runtime) -> None:
    run = _article(writer, runtime)
    body = {"comment_ids": None}

    no_project = writer.post("/projects/no-such-project/articles/anything/comments/fix", json=body)
    no_article = writer.post(
        f"/projects/{run.project_id}/articles/no-such-article/comments/fix", json=body
    )
    wrong_project = writer.post(
        f"/projects/{create_project(writer)['id']}/articles/{run.id}/comments/fix", json=body
    )

    assert [(r.status_code, r.json()) for r in (no_project, no_article, wrong_project)] == [
        (404, {"detail": "No such project."}),
        (404, {"detail": "No such article."}),
        (404, {"detail": "No such article."}),
    ]


# ---------------------------------------------------------------- stopping


def test_a_run_that_is_waiting_is_cancelled_and_the_comments_stay_as_they_were(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)
    asked = fix(run).json()["job_id"]

    response = writer.delete(comment_url(run, "comments", "fix"))

    assert (response.status_code, response.content) == (204, b"")
    (job,) = edit_jobs(runtime, run.id)
    assert (job.id, job.status) == (asked, JobStatus.CANCELLED)
    assert listing(run)["comments"][0]["status"] == "pending"
    assert listing(run)["run"]["running_job_id"] is None


def test_a_run_that_is_running_is_cancelled(writer: Browser, runtime: Runtime) -> None:
    run = _article(writer, runtime)
    fix(run)
    with runtime.transaction() as session:
        JobQueue(session).claim(worker_id="w1")

    assert writer.delete(comment_url(run, "comments", "fix")).status_code == 204

    assert edit_jobs(runtime, run.id)[0].status is JobStatus.CANCELLED


def test_stopping_when_nothing_is_running_is_still_204(writer: Browser, runtime: Runtime) -> None:
    run = _article(writer, runtime)

    assert writer.delete(comment_url(run, "comments", "fix")).status_code == 204


def test_after_stopping_edits_may_be_asked_for_again(writer: Browser, runtime: Runtime) -> None:
    run = _article(writer, runtime)
    fix(run)
    writer.delete(comment_url(run, "comments", "fix"))

    assert fix(run).status_code == 202


def test_stopping_one_article_leaves_the_run_of_another(writer: Browser, runtime: Runtime) -> None:
    stopped = _article(writer, runtime)
    kept = _article(writer, runtime, beside=stopped)
    fix(stopped)
    fix(kept)

    writer.delete(comment_url(stopped, "comments", "fix"))

    assert [job.status for job in edit_jobs(runtime, kept.id)] == [JobStatus.PENDING]


# ---------------------------------------------------------------- where it stands


def _end(
    runtime: Runtime,
    run: Article,
    status: JobStatus,
    *,
    result: dict[str, Any] | None = None,
    error: tuple[str, str] | None = None,
) -> str:
    """A run that was asked for and ended as given; its id."""
    asked = fix(run).json()["job_id"]
    with runtime.transaction() as session:
        queue = JobQueue(session, clock=runtime.clock)
        claimed = queue.claim(worker_id="w1")
        assert claimed is not None
        if status is JobStatus.SUCCEEDED:
            queue.complete(asked, worker_id="w1", result=result or {})
        elif status is JobStatus.FAILED:
            assert error is not None
            queue.fail(asked, worker_id="w1", error_type=error[0], error_message=error[1])
        else:
            queue.cancel(session.get_one(Job, asked))
    return str(asked)


def test_a_run_that_succeeded_reports_what_it_did(
    writer: Browser, runtime: Runtime, clock: SteppedClock
) -> None:
    run = _article(writer, runtime)
    asked = _end(
        runtime,
        run,
        JobStatus.SUCCEEDED,
        result={"proposed": 3, "failed": 2, "skipped": 1, "stale": 4},
    )

    last = listing(run)["run"]["last"]

    assert set(last) == {
        "job_id",
        "status",
        "finished_at",
        "proposed",
        "stale",
        "failed",
        "skipped",
        "error",
    }
    assert (last["job_id"], last["status"], last["error"]) == (asked, "succeeded", None)
    assert (last["proposed"], last["failed"], last["skipped"], last["stale"]) == (3, 2, 1, 4)


def test_a_run_that_stopped_says_why_in_its_own_words(writer: Browser, runtime: Runtime) -> None:
    run = _article(writer, runtime)
    sentence = "The edits stopped: injected LLM failure: authentication."
    _end(runtime, run, JobStatus.FAILED, error=("EditsStopped", sentence))

    last = listing(run)["run"]["last"]

    assert (last["status"], last["error"]) == ("failed", sentence)


def test_a_run_that_failed_for_another_reason_tells_the_writer_to_try_again(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime)
    _end(runtime, run, JobStatus.FAILED, error=("RuntimeError", "a private detail"))

    last = listing(run)["run"]["last"]

    assert last["error"] == "The edits stopped because of an unexpected error. Try again."


def test_a_run_that_ended_without_a_result_counts_the_comments_it_stored_edits_for(
    writer: Browser, runtime: Runtime
) -> None:
    run = _article(writer, runtime, FIRST, SECOND)
    asked = _end(runtime, run, JobStatus.CANCELLED)
    propose(runtime, run, FIRST, SECOND, job_id=asked)
    propose(runtime, run, FIRST, proposal_id="proposal0002", job_id=asked, in_scope=False)

    last = listing(run)["run"]["last"]

    assert (last["status"], last["proposed"], last["failed"], last["skipped"]) == (
        "cancelled",
        2,
        0,
        0,
    )
    assert last["error"] is None


def test_the_newest_ended_run_is_the_last_one(
    writer: Browser, runtime: Runtime, clock: SteppedClock
) -> None:
    run = _article(writer, runtime)
    _end(runtime, run, JobStatus.SUCCEEDED, result={"proposed": 1, "failed": 0, "skipped": 0})
    clock.advance(seconds=100)
    newest = _end(runtime, run, JobStatus.CANCELLED)

    assert listing(run)["run"]["last"]["job_id"] == newest


def test_a_run_of_another_article_is_not_shown(writer: Browser, runtime: Runtime) -> None:
    run = _article(writer, runtime)
    other = _article(writer, runtime, beside=run)
    _end(runtime, other, JobStatus.SUCCEEDED, result={"proposed": 1})

    assert listing(run)["run"] == {"running_job_id": None, "last": None}


def test_the_state_reads_only_the_jobs_of_this_kind(writer: Browser, runtime: Runtime) -> None:
    run = _article(writer, runtime)
    with runtime.transaction() as session:
        job = JobQueue(session).enqueue(
            kind="check_claims", project_id=run.project_id, article_id=run.id
        )
        session.get_one(Job, job.id).status = JobStatus.SUCCEEDED

    assert listing(run)["run"] == {"running_job_id": None, "last": None}
    with runtime.read_transaction() as session:
        assert session.scalars(select(Job.kind)).all() == ["check_claims"]
