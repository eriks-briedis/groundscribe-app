"""The worker: claim a job, run its handler, record what happened.

The worker knows nothing about what a job does. It is handed a table of handlers
and runs one; everything either side of that call is about claiming, liveness,
failure and progress.

**No transaction is held while a handler runs.** A handler is given a
:class:`JobContext`, not a session. It opens a short transaction each time it
has something to read or write and holds none while it waits on a model, so a
job that takes minutes blocks other writers for milliseconds. The worker follows
the same rule: claiming, heartbeating, emitting an event and finishing are each
a transaction of their own.

**The worker's database work is synchronous, so it owns its event loop.** Every
claim, heartbeat and event is a blocking call, and on a busy database one can
wait as long as the busy timeout. A worker therefore never shares a loop with
anything that must stay responsive: ``groundscribe worker run`` gives it the
process's loop, and a server runs it through :class:`WorkerThread`, on a loop
and a thread of its own.

**A job that fails for good can say so to what it was about.** A kind may
register a failure hook: it runs, in a transaction of its own, once a job of
that kind has used its last attempt, so the thing the job was working on (a
source revision that says "processing") does not wait for ever for a result
that will not come. A hook that raises is logged and changes nothing about the
job.

**Handlers should not block that loop for long.** The heartbeat that keeps a
running job's lease alive is a task on it; slow synchronous work belongs in
``asyncio.to_thread``.

**Several jobs run at once.** A job spends nearly all of its time waiting on a
model, so one that takes minutes would hold up every other writer's work if jobs
ran one at a time. The long-running loop runs ``concurrency`` slots, each of which
claims a job, runs it and claims the next. Everything about a job (its claim, its
heartbeat and lease, its cancellation, its release when the worker is told to
stop) is keyed by that job, so a slot neither sees nor disturbs another's.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import signal
import threading
from collections.abc import Awaitable, Callable, Mapping
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from groundscribe.db import TransactionFactory
from groundscribe.jobs import schemas
from groundscribe.jobs.enums import JobStatus
from groundscribe.jobs.models import Job
from groundscribe.jobs.queue import DEFAULT_LEASE, JobQueue
from groundscribe.observability.logging import Correlation, event_logger

#: How often a running job's heartbeat is refreshed. Many times inside one
#: lease, so a few missed beats on a busy database do not cost the claim.
DEFAULT_HEARTBEAT_SECONDS = 30.0

#: How often a long-running worker looks for jobs another worker abandoned.
DEFAULT_RECOVER_SECONDS = 60.0

Sleeper = Callable[[float], Awaitable[None]]

#: Told that a job failed for good, with the session of its own transaction.
FailureHook = Callable[[Session, schemas.Job], None]


class UnknownJobKind(Exception):
    """Nothing is registered to run a job's kind.

    A failure rather than a silent skip: a job no worker can run would otherwise
    sit pending forever, and "queued" and "unrunnable" would look identical to
    everyone waiting on it.
    """


@dataclass(frozen=True)
class JobOutcome:
    """What a handler produced, summarised onto the job row."""

    result: dict[str, Any] = field(default_factory=dict)


class JobContext:
    """What a handler is given: the job, and the only ways to the database.

    There is no session here on purpose. :meth:`transaction` opens a short unit
    of work that commits when its block exits; a handler takes what it needs out
    of one, makes its model call with none open, and opens another to store the
    result.
    """

    def __init__(
        self, job: schemas.Job, *, transaction: TransactionFactory, worker_id: str
    ) -> None:
        #: The job as it was when claimed.
        self.job = job
        self._transaction = transaction
        self._worker_id = worker_id

    def transaction(self) -> AbstractContextManager[Session]:
        """One short unit of work: commits on a clean exit, rolls back on an error."""
        return self._transaction()

    def emit(self, event_type: str, payload: Mapping[str, Any] | None = None) -> None:
        """Record progress, visible to anyone watching the job as soon as this returns."""
        with self._transaction() as session:
            JobQueue(session).append_event(self.job.id, event_type, payload)

    def cancelled(self) -> bool:
        """Whether this job should stop: it was cancelled, or its claim was lost.

        Worth asking before starting anything expensive and before storing a
        result. A handler that sees ``True`` returns or raises; whatever it then
        reports about the job is discarded.
        """
        with self._transaction() as session:
            return not JobQueue(session).is_held(self.job.id, worker_id=self._worker_id)


#: Runs one kind of job. Registered by name in the worker's handler table.
JobHandler = Callable[[JobContext], Awaitable[JobOutcome]]


class Worker:
    """Drains the job queue, up to ``concurrency`` jobs at a time."""

    def __init__(
        self,
        *,
        transaction: TransactionFactory,
        handlers: Mapping[str, JobHandler],
        on_failed: Mapping[str, FailureHook] | None = None,
        worker_id: str = "worker",
        concurrency: int = 1,
        lease: timedelta = DEFAULT_LEASE,
        heartbeat_seconds: float = DEFAULT_HEARTBEAT_SECONDS,
        clock: Callable[[], datetime] | None = None,
        sleep: Sleeper | None = None,
    ) -> None:
        if concurrency < 1:
            raise ValueError("a worker runs at least one job at a time")
        self._concurrency = concurrency
        self._transaction = transaction
        self._handlers = dict(handlers)
        self._on_failed = dict(on_failed or {})
        self.worker_id = worker_id
        self._lease = lease
        self._heartbeat_seconds = heartbeat_seconds
        self._clock = clock
        self._sleep = sleep or asyncio.sleep
        self._log = event_logger(__name__)
        self._stopping = asyncio.Event()
        #: The handler of each job running now, by job id.
        self._running: dict[str, asyncio.Task[JobOutcome]] = {}

    # ------------------------------------------------------------------
    # Recovery
    # ------------------------------------------------------------------

    def recover(self) -> tuple[schemas.Job, ...]:
        """Take back jobs whose worker stopped reporting.

        A worker is the only thing positioned to notice that another one died:
        the dead process cannot report it.
        """
        with self._transaction() as session:
            lost = self._queue(session).reclaim_expired(lease=self._lease)
            reclaimed = tuple(schemas.Job.model_validate(job) for job in lost)
        for job in reclaimed:
            self._emit(job, "job.reclaimed", level=logging.WARNING, error_type=job.error_type)
            if job.status is JobStatus.FAILED:
                self._tell_failed_for_good(job)
        return reclaimed

    # ------------------------------------------------------------------
    # Running
    # ------------------------------------------------------------------

    async def run_once(self) -> schemas.Job | None:
        """Claim and run one job, or report that there was nothing to do."""
        with self._transaction() as session:
            claimed = self._queue(session).claim(worker_id=self.worker_id)
            job = schemas.Job.model_validate(claimed) if claimed is not None else None
        if job is None:
            return None

        self._emit(job, "job.claimed")
        heartbeat = asyncio.create_task(self._keep_alive(job.id))
        try:
            outcome = await self._run_handler(job)
        except asyncio.CancelledError:
            self._release(job)
            raise
        except Exception as exc:
            self._fail(job, exc)
        else:
            self._complete(job, outcome)
        finally:
            heartbeat.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await heartbeat
        return self._reload(job)

    async def run_until_idle(self, *, limit: int | None = None) -> tuple[schemas.Job, ...]:
        """Run jobs one after another until the queue is empty: what a one-shot run wants."""
        done: list[schemas.Job] = []
        while limit is None or len(done) < limit:
            job = await self.run_once()
            if job is None:
                break
            done.append(job)
        return tuple(done)

    async def run_forever(
        self,
        *,
        poll_seconds: float = 1.0,
        recover_seconds: float = DEFAULT_RECOVER_SECONDS,
        install_signal_handlers: bool = True,
    ) -> None:
        """Run jobs as they arrive until told to stop, up to ``concurrency`` at once.

        Recovery runs at the start and then every ``recover_seconds``.

        SIGTERM or SIGINT stops the loop once the jobs in hand have finished.
        A second signal interrupts them and hands each back to the queue unrun.
        """
        loop = asyncio.get_running_loop()
        signals = (signal.SIGTERM, signal.SIGINT) if install_signal_handlers else ()
        for signum in signals:
            loop.add_signal_handler(signum, self.stop)
        try:
            self._recover_unless_busy()
            recovering = asyncio.create_task(self._recover_every(recover_seconds))
            slots = [
                asyncio.create_task(self._run_slot(poll_seconds)) for _ in range(self._concurrency)
            ]
            try:
                await asyncio.gather(recovering, *slots)
            finally:
                # Whatever ended the loop, nothing is left running behind it: a job
                # still in hand is handed back to the queue as its slot is cancelled.
                recovering.cancel()
                for slot in slots:
                    slot.cancel()
                await asyncio.gather(recovering, *slots, return_exceptions=True)
        finally:
            for signum in signals:
                loop.remove_signal_handler(signum)

    def stop(self) -> None:
        """Ask the loop to stop; asked twice, interrupt the jobs in hand."""
        if self._stopping.is_set():
            for handler in list(self._running.values()):
                handler.cancel()
        self._stopping.set()

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    async def _run_slot(self, poll_seconds: float) -> None:
        """Claim and run jobs one after another, until told to stop."""
        while not self._stopping.is_set():
            try:
                job = await self.run_once()
            except asyncio.CancelledError:
                # Our own interruption of the job in hand ends the slot;
                # anybody else's cancellation is theirs to see.
                if self._stopping.is_set():
                    break
                raise
            except OperationalError as exc:
                # A database that is busy or briefly unreachable is a reason
                # to wait, not for the process that runs every job to exit.
                self._log.error("worker.database_unavailable", exception=exc)
                job = None
            if job is None:
                await self._idle(poll_seconds)

    async def _recover_every(self, seconds: float) -> None:
        """Take back jobs other workers abandoned, every ``seconds``, until cancelled."""
        while not self._stopping.is_set():
            await self._idle(seconds)
            if not self._stopping.is_set():
                self._recover_unless_busy()

    def _recover_unless_busy(self) -> None:
        try:
            self.recover()
        except OperationalError as exc:
            self._log.error("worker.database_unavailable", exception=exc)

    async def _run_handler(self, job: schemas.Job) -> JobOutcome:
        handler = self._handlers.get(job.kind)
        if handler is None:
            raise UnknownJobKind(f"no handler is registered for {job.kind!r}")
        context = JobContext(job, transaction=self._transaction, worker_id=self.worker_id)
        # A task of its own, so a second stop signal can interrupt exactly this.
        running = asyncio.ensure_future(handler(context))
        self._running[job.id] = running
        try:
            return await running
        finally:
            del self._running[job.id]

    async def _keep_alive(self, job_id: str) -> None:
        """Refresh the job's heartbeat until cancelled, so its lease cannot expire."""
        while True:
            await self._sleep(self._heartbeat_seconds)
            try:
                with self._transaction() as session:
                    held = self._queue(session).heartbeat(job_id, worker_id=self.worker_id)
            except OperationalError as exc:
                # One missed beat is survivable; the next one is seconds away.
                self._log.warning(
                    "job.heartbeat_failed", Correlation(job_id=job_id), error=str(exc)
                )
                continue
            if not held:
                return

    async def _idle(self, seconds: float) -> None:
        """Wait for the next poll, or less if a stop arrives first."""
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(self._stopping.wait(), timeout=seconds)

    def _complete(self, job: schemas.Job, outcome: JobOutcome) -> None:
        with self._transaction() as session:
            queue = self._queue(session)
            held = queue.complete(job.id, worker_id=self.worker_id, result=outcome.result)
            if held:
                queue.append_event(job.id, "job.completed", {"result": outcome.result})
        self._log_outcome(job, "job.completed", held)

    def _fail(self, job: schemas.Job, exc: Exception) -> None:
        detail = {"error_type": type(exc).__name__, "error_message": str(exc)}
        with self._transaction() as session:
            queue = self._queue(session)
            held = queue.fail(job.id, worker_id=self.worker_id, **detail)
            if held:
                queue.append_event(job.id, "job.failed", detail)
            for_good = held and session.get_one(Job, job.id).status is JobStatus.FAILED
        self._log_outcome(job, "job.failed", held, level=logging.ERROR, **detail)
        if for_good:
            self._tell_failed_for_good(job)

    def _tell_failed_for_good(self, job: schemas.Job) -> None:
        hook = self._on_failed.get(job.kind)
        if hook is None:
            return
        try:
            with self._transaction() as session:
                hook(session, schemas.Job.model_validate(session.get_one(Job, job.id)))
        except Exception as exc:
            # The job is already failed, and whatever the hook would have done
            # is left undone: no reason to stop the worker.
            self._log.error(
                "job.failure_hook_failed", _correlation(job), kind=job.kind, exception=exc
            )

    def _release(self, job: schemas.Job) -> None:
        with self._transaction() as session:
            queue = self._queue(session)
            held = queue.release(job.id, worker_id=self.worker_id)
            if held:
                queue.append_event(job.id, "job.released")
        self._log_outcome(job, "job.released", held, level=logging.WARNING)

    def _emit(
        self, job: schemas.Job, event_type: str, *, level: int = logging.INFO, **detail: Any
    ) -> None:
        """Record a lifecycle event on the job, and log it."""
        with self._transaction() as session:
            self._queue(session).append_event(job.id, event_type, detail)
        self._log.log(level, event_type, _correlation(job), kind=job.kind, **detail)

    def _log_outcome(
        self,
        job: schemas.Job,
        event_type: str,
        held: bool,
        *,
        level: int = logging.INFO,
        **detail: Any,
    ) -> None:
        """Log how a job ended — or that it had stopped being this worker's to end."""
        if held:
            self._log.log(level, event_type, _correlation(job), kind=job.kind, **detail)
        else:
            self._log.warning("job.abandoned", _correlation(job), kind=job.kind, wanted=event_type)

    def _reload(self, job: schemas.Job) -> schemas.Job:
        with self._transaction() as session:
            return schemas.Job.model_validate(session.get_one(Job, job.id))

    def _queue(self, session: Session) -> JobQueue:
        return JobQueue(session, clock=self._clock)


def _correlation(job: schemas.Job) -> Correlation:
    return Correlation(
        user_id=job.user_id, project_id=job.project_id, article_id=job.article_id, job_id=job.id
    )


class WorkerThread:
    """A worker on an event loop of its own, in a thread of its own.

    How a server runs a worker in its process: whatever the worker waits for,
    the server's loop keeps answering requests.
    """

    def __init__(self, worker: Worker) -> None:
        self._worker = worker
        self._loop: asyncio.AbstractEventLoop | None = None
        self._started = threading.Event()
        # A daemon, so a job that ignores its interruption cannot keep a
        # stopping process alive.
        self._thread = threading.Thread(
            target=self._run, name=f"worker-{worker.worker_id}", daemon=True
        )
        self._log = event_logger(__name__)

    def start(self) -> None:
        """Start the worker and return once its loop is running."""
        self._thread.start()
        self._started.wait()

    def stop(self) -> None:
        """Ask the worker to stop; asked twice, interrupt the job in hand."""
        loop = self._loop
        if loop is not None and not loop.is_closed():
            # The worker's state belongs to its loop, so the request is made there.
            loop.call_soon_threadsafe(self._worker.stop)

    def join(self, timeout: float | None = None) -> bool:
        """Wait for the worker to finish; whether it has."""
        self._thread.join(timeout)
        return not self._thread.is_alive()

    def _run(self) -> None:
        try:
            asyncio.run(self._serve())
        except Exception as exc:
            # Nothing awaits this thread while the server is up, so a worker
            # that dies has to say so itself.
            self._log.error("worker.crashed", exception=exc)
        finally:
            self._started.set()

    async def _serve(self) -> None:
        self._loop = asyncio.get_running_loop()
        self._started.set()
        # Signals belong to the process's main thread, which is the server's.
        await self._worker.run_forever(install_signal_handlers=False)


__all__ = [
    "DEFAULT_HEARTBEAT_SECONDS",
    "DEFAULT_RECOVER_SECONDS",
    "FailureHook",
    "JobContext",
    "JobHandler",
    "JobOutcome",
    "UnknownJobKind",
    "Worker",
    "WorkerThread",
]
