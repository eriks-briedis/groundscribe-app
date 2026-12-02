"""Asking for a check over HTTP, discarding proposals, and reading where checking stands."""

from __future__ import annotations

from typing import Any

import pytest
from sqlalchemy import func, select

from account_helpers import Browser, SteppedClock
from checking_helpers import (
    PASSED,
    answer,
    ask,
    check,
    jobs,
    nothing_new,
    started,
    supports,
)
from claim_helpers import CLAIM, Article, article
from connection_helpers import saved
from document_helpers import doc, paragraph
from groundscribe.app.runtime import Runtime
from groundscribe.checking.limits import MAX_CHECKS_PER_MINUTE
from groundscribe.claims.enums import ClaimKind, ClaimOrigin, ClaimState
from groundscribe.claims.models import Claim, PendingAnchor
from groundscribe.jobs.enums import JobStatus
from groundscribe.jobs.queue import JobQueue
from groundscribe.llm.fake import FakeLLMClient, InjectableFailure
from project_helpers import article_path, create_article

CONNECT_FIRST = {"detail": "Add a model connection in Settings first.", "field": "connection"}


def _pending_claim(
    run: Article,
    runtime: Runtime,
    *,
    text: str = PASSED,
    claim_id: str = "pending001",
    article_id: str | None = None,
) -> str:
    """A claim a check found, not marked in the article yet: in ``run``'s, or in ``article_id``."""
    with runtime.transaction() as session:
        session.add(
            Claim(
                id=claim_id,
                article_id=run.id if article_id is None else article_id,
                text=text,
                text_hash="hash",
                state=ClaimState.UNCHECKED,
                kind=ClaimKind.FACTUAL,
                origin=ClaimOrigin.MODEL_CHECK,
                attached=False,
                pending_anchor=PendingAnchor(block_id="b000000001", start=0, end=4, quote=text[:4]),
                created_at=runtime.clock(),
                updated_at=runtime.clock(),
            )
        )
    return claim_id


# ---------------------------------------------------------------- asking


def test_a_check_is_refused_without_a_saved_model_connection(
    writer: Browser, runtime: Runtime
) -> None:
    run = Article(writer, runtime, article())

    response = ask(run)

    assert (response.status_code, response.json()) == (409, CONNECT_FIRST)
    assert jobs(runtime, run.id) == []


def test_a_check_is_queued_for_the_owner_and_the_article_and_answers_with_its_job(
    writer: Browser, runtime: Runtime
) -> None:
    saved(writer)
    run = Article(writer, runtime, article())

    response = ask(run, "claims", claim_ids=[CLAIM, CLAIM, "claim00002"])

    assert response.status_code == 202
    assert set(response.json()) == {"job_id"}
    (job,) = jobs(runtime, run.id)
    me = writer.user()
    assert me is not None
    assert (job.id, job.kind, job.status) == (
        response.json()["job_id"],
        "check_claims",
        JobStatus.PENDING,
    )
    assert (job.user_id, job.project_id, job.article_id, job.dedupe_key) == (
        me["id"],
        run.project_id,
        run.id,
        f"check:{run.id}",
    )
    assert job.payload == {"scope": "claims", "claim_ids": [CLAIM, "claim00002"]}
    assert writer.get(f"/jobs/{job.id}").json()["status"] == "pending"


@pytest.mark.parametrize("scope", ["all", "open"])
def test_the_other_scopes_are_queued_without_claim_ids(
    writer: Browser, runtime: Runtime, scope: str
) -> None:
    saved(writer)
    run = Article(writer, runtime, article())

    assert ask(run, scope).status_code == 202

    assert jobs(runtime, run.id)[0].payload == {"scope": scope, "claim_ids": []}


@pytest.mark.parametrize(
    ("scope", "body"),
    [
        ("claims", {}),
        ("claims", {"claim_ids": None}),
        ("claims", {"claim_ids": []}),
        ("claims", {"claim_ids": [f"claim{n:05d}" for n in range(201)]}),
        ("all", {"claim_ids": [CLAIM]}),
        ("open", {"claim_ids": []}),
    ],
)
def test_claim_ids_are_required_for_named_claims_and_for_nothing_else(
    writer: Browser, runtime: Runtime, scope: str, body: dict[str, Any]
) -> None:
    saved(writer)
    run = Article(writer, runtime, article())

    response = ask(run, scope, **body)

    assert response.status_code == 422
    assert response.json()["field"] == "claim_ids"
    assert jobs(runtime, run.id) == []


def test_two_hundred_claims_may_be_named(writer: Browser, runtime: Runtime) -> None:
    saved(writer)
    run = Article(writer, runtime, article())

    assert ask(run, "claims", claim_ids=[f"claim{n:05d}" for n in range(200)]).status_code == 202


def test_a_scope_that_does_not_exist_is_refused(writer: Browser, runtime: Runtime) -> None:
    saved(writer)
    run = Article(writer, runtime, article())

    assert ask(run, "everything").status_code == 422


def test_an_article_that_does_not_exist_is_not_found(writer: Browser) -> None:
    saved(writer)

    response = writer.post(
        "/projects/no-such-project/articles/no-such-article/claims/check", json={"scope": "all"}
    )

    assert response.status_code == 404


def test_only_six_checks_a_minute_are_taken_for_one_article(
    writer: Browser, runtime: Runtime, clock: SteppedClock
) -> None:
    saved(writer)
    run = Article(writer, runtime, article())
    for _ in range(MAX_CHECKS_PER_MINUTE):
        assert ask(run).status_code == 202
        clock.advance(seconds=5)

    refused = ask(run)

    assert (refused.status_code, refused.headers["Retry-After"]) == (429, "30")
    assert refused.json() == {
        "detail": "Too many checks in a short time. Wait a moment and try again."
    }
    assert len(jobs(runtime, run.id)) == MAX_CHECKS_PER_MINUTE
    clock.advance(seconds=31)
    assert ask(run).status_code == 202


def test_the_limit_is_per_article(writer: Browser, runtime: Runtime) -> None:
    saved(writer)
    busy = Article(writer, runtime, article())
    other = Article(writer, runtime, article())
    for _ in range(MAX_CHECKS_PER_MINUTE):
        ask(busy)

    assert ask(busy).status_code == 429
    assert ask(other).status_code == 202


def test_a_check_waiting_in_the_queue_is_replaced_by_the_newer_request(
    writer: Browser, runtime: Runtime, clock: SteppedClock
) -> None:
    saved(writer)
    run = Article(writer, runtime, article())

    first = ask(run, "open").json()["job_id"]
    clock.advance(seconds=1)
    second = ask(run, "all").json()["job_id"]

    older, newer = jobs(runtime, run.id)
    assert first != second
    assert (older.id, older.status, older.superseded_by_id) == (first, JobStatus.SUPERSEDED, second)
    assert (newer.id, newer.status, newer.payload["scope"]) == (second, JobStatus.PENDING, "all")


def test_a_check_that_is_running_is_not_interrupted_and_the_request_is_answered_with_it(
    writer: Browser, runtime: Runtime
) -> None:
    saved(writer)
    run = Article(writer, runtime, article())
    running = ask(run, "open").json()["job_id"]
    with runtime.transaction() as session:
        assert JobQueue(session).claim(worker_id="w1") is not None

    again = ask(run, "all")

    assert (again.status_code, again.json()) == (202, {"job_id": running})
    (only,) = jobs(runtime, run.id)
    assert (only.status, only.payload["scope"]) == (JobStatus.RUNNING, "open")


async def test_a_new_request_is_taken_once_the_running_check_has_ended(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient, clock: SteppedClock
) -> None:
    run = await started(writer, check_runtime, article())
    nothing_new(model, 2)
    answer(model, supports("C1"))
    answer(model, supports("C1"))
    first = await check(check_runtime, run)
    clock.advance(seconds=1)

    second = ask(run)

    assert second.json()["job_id"] != first.id
    assert [job.status for job in jobs(check_runtime, run.id)] == [
        JobStatus.SUCCEEDED,
        JobStatus.PENDING,
    ]


# ---------------------------------------------------------------- discarding a proposal


def test_a_proposal_that_could_not_be_marked_can_be_discarded(
    writer: Browser, runtime: Runtime
) -> None:
    run = Article(writer, runtime, article())
    pending = _pending_claim(run, runtime)

    response = writer.delete(run.url(pending))

    assert (response.status_code, response.content) == (204, b"")
    assert writer.get(run.url(pending)).status_code == 404
    with runtime.read_transaction() as session:
        assert (
            session.execute(
                select(func.count()).select_from(Claim).where(Claim.id == pending)
            ).scalar_one()
            == 0
        )


def test_a_claim_that_is_part_of_the_article_cannot_be_discarded(
    writer: Browser, runtime: Runtime
) -> None:
    run = Article(writer, runtime, article())

    response = writer.delete(run.url(CLAIM))

    assert (response.status_code, response.json()) == (
        409,
        {"detail": "This claim is part of the article. Remove its mark in the editor instead."},
    )
    assert run.state() == "unchecked"


def test_a_claim_whose_mark_was_removed_cannot_be_discarded_either(
    writer: Browser, runtime: Runtime
) -> None:
    run = Article(writer, runtime, article())
    run.save(doc(paragraph(2, "Nothing marked.")), checkpoint=True)

    assert writer.delete(run.url(CLAIM)).status_code == 409
    assert [c["id"] for c in run.claims("detached")["claims"]] == [CLAIM]


def test_a_claim_of_another_article_is_not_found_when_discarding(
    writer: Browser, runtime: Runtime
) -> None:
    run = Article(writer, runtime, article())
    other = Article(writer, runtime, article(claim_id="claim00009"))
    pending = _pending_claim(other, runtime)

    assert writer.delete(run.url(pending)).status_code == 404
    assert writer.delete(run.url("claim99999")).status_code == 404


def test_a_claim_of_another_article_of_the_project_is_not_found_when_discarding(
    writer: Browser, runtime: Runtime
) -> None:
    run = Article(writer, runtime, article())
    second = create_article(writer, run.project)
    pending = _pending_claim(run, runtime, article_id=second["id"])

    assert writer.delete(run.url(pending)).status_code == 404
    assert run.claims()["pending"] == []
    assert writer.get(f"{article_path(run.project, second)}/claims/{pending}").status_code == 200


# ---------------------------------------------------------------- where checking stands


def test_the_list_shows_the_proposals_oldest_first_apart_from_the_claims(
    writer: Browser, runtime: Runtime, clock: SteppedClock
) -> None:
    run = Article(writer, runtime, article())
    _pending_claim(run, runtime, claim_id="pending002")
    clock.advance(minutes=1)
    _pending_claim(run, runtime, text="The reranker was off", claim_id="pending001")

    listed = run.claims()

    assert [c["id"] for c in listed["pending"]] == ["pending002", "pending001"]
    assert [c["id"] for c in listed["claims"]] == [CLAIM]
    assert listed["counts"]["unchecked"] == 1
    assert listed["pending"][0]["pending_anchor"] == {
        "block_id": "b000000001",
        "start": 0,
        "end": 4,
        "quote": "6 of",
    }
    assert set(listed["pending"][0]) == set(listed["claims"][0])


def test_a_check_that_is_waiting_or_running_is_shown_by_its_job(
    writer: Browser, runtime: Runtime
) -> None:
    saved(writer)
    run = Article(writer, runtime, article())
    assert run.claims()["check"] == {"running_job_id": None, "last": None}

    waiting = ask(run).json()["job_id"]
    assert run.claims()["check"]["running_job_id"] == waiting

    with runtime.transaction() as session:
        JobQueue(session).claim(worker_id="w1")
    assert run.claims()["check"] == {"running_job_id": waiting, "last": None}


async def test_the_last_check_is_what_the_newest_finished_job_reported(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient, clock: SteppedClock
) -> None:
    run = await started(writer, check_runtime, article())
    nothing_new(model)
    answer(model, supports("C1"))

    job = await check(check_runtime, run)

    assert job.completed_at is not None
    check_state = run.claims()["check"]
    assert check_state["running_job_id"] is None
    assert check_state["last"] == {
        "finished_at": job.completed_at.isoformat().replace("+00:00", "Z"),
        "revision_ordinal": 1,
        "checked": 1,
        "proposed": 0,
        "discarded": 0,
        "error": None,
    }


async def test_a_check_that_stopped_on_an_error_is_the_last_one_with_its_sentence(
    writer: Browser, check_runtime: Runtime, model: FakeLLMClient, clock: SteppedClock
) -> None:
    run = await started(writer, check_runtime, article())
    nothing_new(model)
    answer(model, supports("C1"))
    await check(check_runtime, run)
    clock.advance(minutes=2)
    nothing_new(model)
    model.script_failure("check_claims", InjectableFailure.AUTHENTICATION)

    await check(check_runtime, run)

    last = run.claims()["check"]["last"]
    assert last["error"] == "The check stopped: injected LLM failure: authentication."
    assert (last["revision_ordinal"], last["checked"], last["proposed"], last["discarded"]) == (
        None,
        0,
        0,
        0,
    )
