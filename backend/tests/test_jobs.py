"""The queue: deduplication, supersession, claiming, leases and events."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy.orm import Session

from account_helpers import add_article, add_project, add_user
from groundscribe.jobs import schemas
from groundscribe.jobs.enums import JobStatus
from groundscribe.jobs.models import Job
from groundscribe.jobs.queue import DEFAULT_LEASE, WORKER_LOST, JobQueue
from job_helpers import Clock, make_queue


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def queue(db_session: Session, clock: Clock) -> JobQueue:
    add_user(db_session, "writer")
    add_project(db_session, "project-1", owner_id="writer")
    add_article(db_session, "article-1", project_id="project-1")
    return make_queue(db_session, clock)


# ---------------------------------------------------------------- enqueueing


def test_a_job_is_queued_pending_with_its_owner_and_payload(queue: JobQueue) -> None:
    job = queue.enqueue(
        kind="check_claims",
        payload={"revision": 3},
        user_id="writer",
        project_id="project-1",
        article_id="article-1",
        max_attempts=2,
    )

    assert job.status is JobStatus.PENDING
    assert job.kind == "check_claims"
    assert (job.user_id, job.project_id, job.article_id) == ("writer", "project-1", "article-1")
    assert job.payload == {"revision": 3}
    assert (job.attempts, job.max_attempts) == (0, 2)
    assert queue.get(job.id) is job


def test_owner_columns_are_optional(queue: JobQueue) -> None:
    job = queue.enqueue(kind="housekeeping")

    assert (job.user_id, job.project_id, job.article_id) == (None, None, None)


def test_the_same_key_hands_back_the_live_job(queue: JobQueue) -> None:
    first = queue.enqueue(kind="check_claims", dedupe_key="check:article-1")
    second = queue.enqueue(kind="check_claims", dedupe_key="check:article-1")

    assert second is first


def test_without_a_key_every_request_is_its_own_job(queue: JobQueue) -> None:
    first = queue.enqueue(kind="extract_source")
    second = queue.enqueue(kind="extract_source")

    assert first.id != second.id
    assert first.dedupe_key == first.id


def test_a_finished_job_frees_its_key(queue: JobQueue) -> None:
    first = queue.enqueue(kind="check_claims", dedupe_key="k")
    queue.claim(worker_id="w1")
    assert queue.complete(first.id, worker_id="w1", result={"checked": 4}) is True

    second = queue.enqueue(kind="check_claims", dedupe_key="k")

    assert second.id != first.id
    assert first.dedupe_key == "k" and first.active_key is None


def test_superseding_replaces_waiting_work_and_links_it(queue: JobQueue) -> None:
    old = queue.enqueue(kind="check_claims", dedupe_key="k", payload={"revision": 1})
    new = queue.enqueue(
        kind="check_claims", dedupe_key="k", payload={"revision": 2}, supersede=True
    )

    assert old.status is JobStatus.SUPERSEDED
    assert old.superseded_by_id == new.id
    assert old.completed_at is not None
    assert queue.active("k") is new


def test_a_running_job_cannot_be_superseded(queue: JobQueue) -> None:
    running = queue.enqueue(kind="check_claims", dedupe_key="k")
    queue.claim(worker_id="w1")

    returned = queue.enqueue(kind="check_claims", dedupe_key="k", supersede=True)

    assert returned is running
    assert running.status is JobStatus.RUNNING


def test_a_key_stranded_on_a_finished_row_is_repaired(queue: JobQueue, db_session: Session) -> None:
    stranded = queue.enqueue(kind="check_claims", dedupe_key="k")
    stranded.status = JobStatus.CANCELLED
    db_session.flush()

    replacement = queue.enqueue(kind="check_claims", dedupe_key="k")

    assert replacement.id != stranded.id
    assert stranded.active_key is None


# ---------------------------------------------------------------- claiming


def test_claiming_takes_the_oldest_pending_job(queue: JobQueue) -> None:
    first = queue.enqueue(kind="a")
    queue.enqueue(kind="b")

    claimed = queue.claim(worker_id="w1")

    assert claimed is not None and claimed.id == first.id
    assert claimed.status is JobStatus.RUNNING
    assert claimed.claimed_by == "w1"
    assert claimed.attempts == 1
    assert claimed.heartbeat_at == claimed.claimed_at


def test_a_job_is_claimed_once(queue: JobQueue) -> None:
    queue.enqueue(kind="a")

    assert queue.claim(worker_id="w1") is not None
    assert queue.claim(worker_id="w2") is None


def test_only_the_holder_may_heartbeat_complete_or_fail(queue: JobQueue) -> None:
    job = queue.enqueue(kind="a")
    queue.claim(worker_id="w1")

    assert queue.heartbeat(job.id, worker_id="w2") is False
    assert queue.complete(job.id, worker_id="w2") is False
    assert queue.fail(job.id, worker_id="w2", error_type="X", error_message="x") is False
    assert queue.release(job.id, worker_id="w2") is False
    assert queue.is_held(job.id, worker_id="w2") is False
    assert queue.is_held(job.id, worker_id="w1") is True
    assert queue.is_held("no-such-job", worker_id="w1") is False


def test_a_heartbeat_moves_the_liveness_stamp(queue: JobQueue, db_session: Session) -> None:
    job = queue.enqueue(kind="a")
    queue.claim(worker_id="w1")
    before = job.heartbeat_at

    assert queue.heartbeat(job.id, worker_id="w1") is True

    db_session.refresh(job)
    assert before is not None and job.heartbeat_at is not None
    assert job.heartbeat_at > before


def test_completing_records_the_result(queue: JobQueue, db_session: Session) -> None:
    job = queue.enqueue(kind="a")
    queue.claim(worker_id="w1")

    queue.complete(job.id, worker_id="w1", result={"claims": 9})

    db_session.refresh(job)
    assert job.status is JobStatus.SUCCEEDED
    assert job.result == {"claims": 9}
    assert job.completed_at is not None


def test_a_failure_with_attempts_left_goes_back_to_pending(queue: JobQueue) -> None:
    job = queue.enqueue(kind="a", max_attempts=2)
    queue.claim(worker_id="w1")

    assert queue.fail(job.id, worker_id="w1", error_type="Boom", error_message="first") is True

    assert job.status is JobStatus.PENDING
    assert (job.error_type, job.error_message) == ("Boom", "first")
    assert job.claimed_by is None

    queue.claim(worker_id="w1")
    queue.fail(job.id, worker_id="w1", error_type="Boom", error_message="second")

    assert (job.status.value, job.attempts, job.active_key) == ("failed", 2, None)


def test_releasing_hands_the_job_back_without_spending_an_attempt(
    queue: JobQueue, db_session: Session
) -> None:
    job = queue.enqueue(kind="a")
    queue.claim(worker_id="w1")

    assert queue.release(job.id, worker_id="w1") is True

    db_session.refresh(job)
    assert job.status is JobStatus.PENDING
    assert job.attempts == 0
    assert job.claimed_by is None
    assert queue.claim(worker_id="w2") is not None


def test_cancelling_a_running_job_takes_it_from_its_worker(
    queue: JobQueue, db_session: Session
) -> None:
    job = queue.enqueue(kind="a", dedupe_key="k")
    queue.claim(worker_id="w1")
    db_session.refresh(job)

    queue.cancel(job)

    assert job.status is JobStatus.CANCELLED
    assert queue.is_held(job.id, worker_id="w1") is False
    assert queue.complete(job.id, worker_id="w1", result={"late": True}) is False
    assert job.result == {}
    assert queue.active("k") is None


def test_cancelling_a_finished_job_changes_nothing(queue: JobQueue, db_session: Session) -> None:
    job = queue.enqueue(kind="a")
    queue.claim(worker_id="w1")
    queue.complete(job.id, worker_id="w1")
    db_session.refresh(job)

    queue.cancel(job)

    assert job.status is JobStatus.SUCCEEDED


# ---------------------------------------------------------------- recovery


def test_a_job_whose_worker_went_silent_is_reclaimed(queue: JobQueue, clock: Clock) -> None:
    job = queue.enqueue(kind="a", max_attempts=2)
    queue.claim(worker_id="w1")
    clock.advance(DEFAULT_LEASE + timedelta(seconds=5))

    lost = queue.reclaim_expired()

    assert [found.id for found in lost] == [job.id]
    assert job.status is JobStatus.PENDING
    assert job.error_type == WORKER_LOST
    assert "w1" in (job.error_message or "")


def test_a_reclaimed_job_with_no_attempts_left_fails(queue: JobQueue, clock: Clock) -> None:
    job = queue.enqueue(kind="a")
    queue.claim(worker_id="w1")
    clock.advance(DEFAULT_LEASE + timedelta(seconds=5))

    queue.reclaim_expired()

    assert job.status is JobStatus.FAILED


def test_a_heartbeat_inside_the_lease_keeps_the_claim(
    queue: JobQueue, clock: Clock, db_session: Session
) -> None:
    job = queue.enqueue(kind="a")
    queue.claim(worker_id="w1")
    clock.advance(timedelta(minutes=4))
    queue.heartbeat(job.id, worker_id="w1")
    clock.advance(timedelta(minutes=4))

    assert queue.reclaim_expired() == ()
    db_session.refresh(job)
    assert job.status is JobStatus.RUNNING


# ---------------------------------------------------------------- events


def test_events_are_numbered_per_job_in_order(queue: JobQueue) -> None:
    one = queue.enqueue(kind="a")
    two = queue.enqueue(kind="b")

    queue.append_event(one.id, "job.claimed")
    queue.append_event(two.id, "job.claimed")
    progress = queue.append_event(one.id, "progress", {"done": 2, "of": 5})

    assert progress.sequence == 1
    assert progress.payload == {"done": 2, "of": 5}
    assert [e.type for e in queue.events_after(one.id, -1)] == ["job.claimed", "progress"]
    assert [e.sequence for e in queue.events_after(one.id, 0)] == [1]
    assert [e.sequence for e in queue.events_after(two.id, -1)] == [0]


# ---------------------------------------------------------------- the schema


def test_the_schema_validates_from_the_row_and_is_frozen(queue: JobQueue) -> None:
    row = queue.enqueue(kind="a", payload={"n": 1}, user_id="writer")

    job = schemas.Job.model_validate(row)

    assert set(schemas.Job.model_fields) <= {column.name for column in Job.__table__.columns}
    assert (job.id, job.kind, job.user_id, job.payload) == (row.id, "a", "writer", {"n": 1})
    with pytest.raises(Exception, match="frozen"):
        job.kind = "b"  # type: ignore[misc]


def test_terminal_statuses_are_exactly_the_four_endings() -> None:
    assert {status for status in JobStatus if status.is_terminal} == {
        JobStatus.SUCCEEDED,
        JobStatus.FAILED,
        JobStatus.CANCELLED,
        JobStatus.SUPERSEDED,
    }


def test_the_default_clock_and_ids_are_real(db_session: Session) -> None:
    queue = JobQueue(db_session)

    first = queue.enqueue(kind="a")
    second = queue.enqueue(kind="a")

    assert first.id != second.id
    assert first.created_at.tzinfo is not None
