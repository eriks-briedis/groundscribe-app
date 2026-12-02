"""Enqueueing, claiming and recovering jobs.

The queue holds no in-memory state: every operation is a statement about rows,
so two workers in two processes see exactly what one worker in one process sees.
It is bound to a session and never commits; whoever opened the transaction ends
it.

Three rules the tests pin:

1. **A claim is a conditional update, not a read followed by a write.** The
   worker that loses the race sees zero rows changed and moves on.
2. **Only the worker holding a job may finish it.** Heartbeat, completion and
   failure are conditional on the claim, so a worker whose job was cancelled or
   reclaimed cannot overwrite what happened since.
3. **A worker that dies marks nothing.** Recovery is driven by the absence of a
   heartbeat, not by any signal from the process that failed.
"""

from __future__ import annotations

import uuid
from collections.abc import Callable, Collection, Mapping
from datetime import UTC, datetime, timedelta
from typing import Any, cast

from sqlalchemy import CursorResult, Update, func, select, update
from sqlalchemy.orm import Session

from groundscribe.jobs.enums import JobStatus
from groundscribe.jobs.models import Job, JobEvent

#: How long a claim survives without a heartbeat before the job is taken back.
#: Generous relative to the heartbeat interval: reclaiming a job whose worker is
#: merely slow would run the same work twice, which is worse than waiting.
DEFAULT_LEASE = timedelta(minutes=5)

#: Recorded on a job whose worker vanished: the work did not fail, the process
#: holding it did.
WORKER_LOST = "WorkerLost"

#: The period over which an article's requests for one kind of job are limited.
REQUEST_WINDOW = timedelta(minutes=1)

_LIVE = (JobStatus.PENDING, JobStatus.RUNNING)


def _default_clock() -> datetime:
    return datetime.now(UTC)


def _default_id() -> str:
    return uuid.uuid4().hex


class JobQueue:
    """The jobs table, expressed as the operations a worker and an API need."""

    def __init__(
        self,
        session: Session,
        *,
        clock: Callable[[], datetime] | None = None,
        id_factory: Callable[[], str] | None = None,
    ) -> None:
        self._session = session
        self._clock = clock or _default_clock
        self._new_id = id_factory or _default_id

    # ------------------------------------------------------------------
    # Enqueueing
    # ------------------------------------------------------------------

    def enqueue(
        self,
        *,
        kind: str,
        payload: Mapping[str, Any] | None = None,
        dedupe_key: str | None = None,
        user_id: str | None = None,
        project_id: str | None = None,
        article_id: str | None = None,
        max_attempts: int = 1,
        supersede: bool = False,
    ) -> Job:
        """Queue work, or hand back the live job already queued to do it.

        ``dedupe_key`` names what the work is; two requests with the same key
        share one live job. Without a key every request is its own job.

        ``supersede`` is for a request that *replaces* what is waiting rather
        than repeating it. It cannot touch a running job, so a caller that
        supersedes may still be handed work already in flight; the returned job
        is always the one to watch.
        """
        job_id = self._new_id()
        key = dedupe_key or job_id
        self._free_stale(key)
        existing = self.active(key)
        if existing is not None and (not supersede or existing.status is JobStatus.RUNNING):
            return existing

        now = self._clock()
        job = Job(
            id=job_id,
            kind=kind,
            status=JobStatus.PENDING,
            user_id=user_id,
            project_id=project_id,
            article_id=article_id,
            dedupe_key=key,
            active_key=key,
            payload=dict(payload or {}),
            result={},
            attempts=0,
            max_attempts=max_attempts,
            created_at=now,
        )
        if existing is not None:
            # Ordered writes, because two constraints pull opposite ways: the
            # unique key must be freed before the replacement is inserted, and
            # the replacement must exist before a foreign key points at it.
            _release(existing, status=JobStatus.SUPERSEDED, at=now)
            self._session.flush()

        self._session.add(job)
        self._session.flush()

        if existing is not None:
            existing.superseded_by_id = job.id
            self._session.flush()
        return job

    def active(self, dedupe_key: str) -> Job | None:
        """The live job for ``dedupe_key``, if there is one."""
        return self._session.scalars(
            select(Job).where(Job.active_key == dedupe_key, Job.status.in_(_LIVE))
        ).one_or_none()

    def get(self, job_id: str) -> Job | None:
        return self._session.get(Job, job_id)

    def last_ended(self, kind: str, article_id: str, statuses: Collection[JobStatus]) -> Job | None:
        """The article's newest job of ``kind`` that ended in one of ``statuses``."""
        return self._session.scalars(
            select(Job)
            .where(Job.kind == kind, Job.article_id == article_id, Job.status.in_(list(statuses)))
            .order_by(Job.completed_at.desc(), Job.id)
            .limit(1)
        ).first()

    def wait_for_room(
        self, kind: str, article_id: str, *, limit: int, window: timedelta = REQUEST_WINDOW
    ) -> timedelta | None:
        """How long until the article may ask for another job of ``kind``; ``None`` if it may now.

        At most ``limit`` jobs of a kind are made for an article in any ``window``,
        counted from when they were requested, whatever became of them.
        """
        now = self._clock()
        recent = list(
            self._session.scalars(
                select(Job.created_at)
                .where(
                    Job.kind == kind, Job.article_id == article_id, Job.created_at > now - window
                )
                .order_by(Job.created_at)
            )
        )
        return recent[0] + window - now if len(recent) >= limit else None

    # ------------------------------------------------------------------
    # Claiming and running
    # ------------------------------------------------------------------

    def claim(self, *, worker_id: str) -> Job | None:
        """Take the oldest pending job, or return ``None`` if none is free.

        The read of candidates may be stale — another worker may have taken a
        job since — and that is what the conditional update is for: a stale
        candidate changes no rows and the loop tries the next one.
        """
        now = self._clock()
        candidates = self._session.scalars(
            select(Job.id).where(Job.status == JobStatus.PENDING).order_by(Job.created_at, Job.id)
        ).all()
        for job_id in candidates:
            claimed = self._changed(
                update(Job)
                .where(Job.id == job_id, Job.status == JobStatus.PENDING)
                .values(
                    status=JobStatus.RUNNING,
                    claimed_by=worker_id,
                    claimed_at=now,
                    heartbeat_at=now,
                    attempts=Job.attempts + 1,
                )
            )
            if claimed:
                return self._session.get(Job, job_id, populate_existing=True)
        return None

    def heartbeat(self, job_id: str, *, worker_id: str) -> bool:
        """Say the worker is still alive; false if the job is no longer its own."""
        return self._changed(_held(job_id, worker_id).values(heartbeat_at=self._clock()))

    def is_held(self, job_id: str, *, worker_id: str) -> bool:
        """Whether ``worker_id`` still holds the job: not cancelled, not reclaimed."""
        job = self._session.get(Job, job_id, populate_existing=True)
        return job is not None and job.status is JobStatus.RUNNING and job.claimed_by == worker_id

    def complete(
        self, job_id: str, *, worker_id: str, result: Mapping[str, Any] | None = None
    ) -> bool:
        """Finish a job, recording what it produced; false if it was not ours to finish."""
        return self._changed(
            _held(job_id, worker_id).values(
                status=JobStatus.SUCCEEDED,
                active_key=None,
                completed_at=self._clock(),
                result=dict(result or {}),
            )
        )

    def fail(self, job_id: str, *, worker_id: str, error_type: str, error_message: str) -> bool:
        """Record a failure, retrying if the job has attempts left.

        The error is written either way: a job that succeeds on its second
        attempt still failed once. False if the job was not ours to fail.
        """
        job = self._session.get(Job, job_id, populate_existing=True)
        if job is None or job.status is not JobStatus.RUNNING or job.claimed_by != worker_id:
            return False
        self._fail(job, error_type=error_type, error_message=error_message)
        return True

    def release(self, job_id: str, *, worker_id: str) -> bool:
        """Hand a claimed job back unrun, as though it had never been taken.

        For a worker told to stop mid-job: the work was interrupted, not tried,
        so it does not spend one of the job's attempts.
        """
        return self._changed(
            _held(job_id, worker_id).values(
                status=JobStatus.PENDING,
                claimed_by=None,
                claimed_at=None,
                heartbeat_at=None,
                attempts=Job.attempts - 1,
            )
        )

    def cancel(self, job: Job) -> Job:
        """Stop a job a person no longer wants run.

        A running job's handler finds out at its next cancellation check, and
        whatever it then tries to record against the job is refused.
        """
        if job.status in _LIVE:
            _release(job, status=JobStatus.CANCELLED, at=self._clock())
            self._session.flush()
        return job

    def cancel_for_article(self, article_id: str) -> None:
        """Stop every job of the article that is waiting or running, as its removal needs."""
        live = self._session.scalars(
            select(Job).where(Job.article_id == article_id, Job.status.in_(_LIVE))
        ).all()
        for job in live:
            self.cancel(job)

    def cancel_for_project(self, project_id: str) -> None:
        """Stop every job of the project that is waiting or running, as its removal needs.

        The jobs of its articles and the reading of its sources alike.
        """
        live = self._session.scalars(
            select(Job).where(Job.project_id == project_id, Job.status.in_(_LIVE))
        ).all()
        for job in live:
            self.cancel(job)

    # ------------------------------------------------------------------
    # Events
    # ------------------------------------------------------------------

    def append_event(
        self, job_id: str, event_type: str, payload: Mapping[str, Any] | None = None
    ) -> JobEvent:
        """Add one event to the end of a job's history."""
        highest = self._session.execute(
            select(func.max(JobEvent.sequence)).where(JobEvent.job_id == job_id)
        ).scalar_one()
        event = JobEvent(
            id=self._new_id(),
            job_id=job_id,
            sequence=0 if highest is None else int(highest) + 1,
            type=event_type,
            payload=dict(payload or {}),
            created_at=self._clock(),
        )
        self._session.add(event)
        self._session.flush()
        return event

    def events_after(self, job_id: str, sequence: int) -> list[JobEvent]:
        """A job's events strictly newer than ``sequence``, oldest first."""
        return list(
            self._session.scalars(
                select(JobEvent)
                .where(JobEvent.job_id == job_id, JobEvent.sequence > sequence)
                .order_by(JobEvent.sequence)
            )
        )

    # ------------------------------------------------------------------
    # Recovery
    # ------------------------------------------------------------------

    def reclaim_expired(self, *, lease: timedelta = DEFAULT_LEASE) -> tuple[Job, ...]:
        """Take back jobs whose worker stopped heartbeating.

        A crashed process otherwise leaves its job running forever. Each one is
        failed as :data:`WORKER_LOST`, which re-queues it if attempts remain.
        """
        cutoff = self._clock() - lease
        lost = self._session.scalars(
            select(Job)
            .where(Job.status == JobStatus.RUNNING, Job.heartbeat_at < cutoff)
            .order_by(Job.created_at, Job.id)
        ).all()
        for job in lost:
            self._fail(
                job,
                error_type=WORKER_LOST,
                error_message=f"worker {job.claimed_by} stopped reporting; lease expired",
            )
        return tuple(lost)

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _fail(self, job: Job, *, error_type: str, error_message: str) -> None:
        job.error_type = error_type
        job.error_message = error_message
        if job.attempts < job.max_attempts:
            job.status = JobStatus.PENDING
            job.claimed_by = None
            job.claimed_at = None
            job.heartbeat_at = None
        else:
            _release(job, status=JobStatus.FAILED, at=self._clock())
        self._session.flush()

    def _changed(self, statement: Update) -> bool:
        """Run a conditional update and say whether its condition matched a row."""
        result = cast(
            "CursorResult[Any]",
            self._session.execute(statement),
        )
        return bool(result.rowcount)

    def _free_stale(self, key: str) -> None:
        """Release a key still held by a job that has already finished.

        Every path in here frees the key on a terminal status, but a row that
        reaches one any other way keeps it, and the key is unique: the work
        would become unqueueable. Repaired rather than refused, because holding
        a key on behalf of something that will never run protects nothing.
        """
        stale = self._session.scalars(
            select(Job).where(Job.active_key == key, Job.status.notin_(_LIVE))
        ).all()
        for job in stale:
            job.active_key = None
        if stale:
            self._session.flush()


def _held(job_id: str, worker_id: str) -> Update:
    """An update that applies only while ``worker_id`` holds the running job."""
    return update(Job).where(
        Job.id == job_id, Job.status == JobStatus.RUNNING, Job.claimed_by == worker_id
    )


def _release(job: Job, *, status: JobStatus, at: datetime) -> None:
    """Move a job to a terminal status and free its deduplication key."""
    job.status = status
    job.active_key = None
    job.completed_at = at


__all__ = ["DEFAULT_LEASE", "REQUEST_WINDOW", "WORKER_LOST", "JobQueue"]
