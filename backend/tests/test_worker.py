"""The worker: handlers by name, no transaction across slow work, leases kept alive."""

from __future__ import annotations

import asyncio
import os
import signal
import threading
import time
from collections.abc import Awaitable, Callable
from contextlib import AbstractContextManager
from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.engine import Engine
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from account_helpers import add_user
from groundscribe.db import TransactionFactory, create_engine
from groundscribe.jobs import schemas
from groundscribe.jobs.enums import JobStatus
from groundscribe.jobs.models import Job, JobEvent
from groundscribe.jobs.queue import DEFAULT_LEASE, WORKER_LOST, JobQueue
from groundscribe.jobs.worker import JobContext, JobHandler, JobOutcome, Worker, WorkerThread
from job_helpers import Clock, transactions
from log_helpers import Captured


def _enqueue(transaction: TransactionFactory, **kwargs: object) -> str:
    with transaction() as session:
        return JobQueue(session).enqueue(**kwargs).id  # type: ignore[arg-type]


def _job(transaction: TransactionFactory, job_id: str) -> schemas.Job:
    with transaction() as session:
        return schemas.Job.model_validate(session.get_one(Job, job_id))


def _events(transaction: TransactionFactory, job_id: str) -> list[tuple[str, dict[str, object]]]:
    with transaction() as session:
        rows = session.scalars(
            select(JobEvent).where(JobEvent.job_id == job_id).order_by(JobEvent.sequence)
        )
        return [(row.type, row.payload) for row in rows]


def _worker(
    transaction: TransactionFactory, handlers: dict[str, JobHandler], **kwargs: object
) -> Worker:
    return Worker(transaction=transaction, handlers=handlers, worker_id="w1", **kwargs)  # type: ignore[arg-type]


async def _succeed(context: JobContext) -> JobOutcome:
    return JobOutcome(result={"echo": context.job.payload})


# ---------------------------------------------------------------- running


async def test_a_job_runs_through_the_handler_registered_for_its_kind(
    transaction: TransactionFactory,
) -> None:
    with transaction() as session:
        add_user(session, "writer")
    job_id = _enqueue(transaction, kind="echo", payload={"n": 1}, user_id="writer")

    done = await _worker(transaction, {"echo": _succeed}).run_once()

    assert done is not None
    assert done.status is JobStatus.SUCCEEDED
    assert done.result == {"echo": {"n": 1}}
    assert [name for name, _ in _events(transaction, job_id)] == ["job.claimed", "job.completed"]


async def test_an_empty_queue_is_nothing_to_do(transaction: TransactionFactory) -> None:
    assert await _worker(transaction, {}).run_once() is None


async def test_a_kind_nobody_registered_fails_loudly(transaction: TransactionFactory) -> None:
    job_id = _enqueue(transaction, kind="mystery")

    done = await _worker(transaction, {}).run_once()

    assert done is not None and done.status is JobStatus.FAILED
    assert done.error_type == "UnknownJobKind"
    assert "mystery" in (done.error_message or "")
    assert _events(transaction, job_id)[-1][0] == "job.failed"


async def test_a_handler_that_raises_fails_the_job_and_keeps_its_progress(
    transaction: TransactionFactory,
) -> None:
    async def explode(context: JobContext) -> JobOutcome:
        context.emit("progress", {"step": 1})
        raise RuntimeError("the model endpoint is down")

    job_id = _enqueue(transaction, kind="explode")

    done = await _worker(transaction, {"explode": explode}).run_once()

    assert done is not None and done.status is JobStatus.FAILED
    assert (done.error_type, done.error_message) == ("RuntimeError", "the model endpoint is down")
    assert _events(transaction, job_id) == [
        ("job.claimed", {}),
        ("progress", {"step": 1}),
        (
            "job.failed",
            {"error_type": "RuntimeError", "error_message": "the model endpoint is down"},
        ),
    ]


async def test_a_failed_job_with_attempts_left_is_run_again(
    transaction: TransactionFactory,
) -> None:
    calls = 0

    async def flaky(context: JobContext) -> JobOutcome:
        nonlocal calls
        calls += 1
        if calls == 1:
            raise RuntimeError("first time unlucky")
        return JobOutcome(result={"attempt": context.job.attempts})

    job_id = _enqueue(transaction, kind="flaky", max_attempts=2)

    done = await _worker(transaction, {"flaky": flaky}).run_until_idle()

    assert [job.status for job in done] == [JobStatus.PENDING, JobStatus.SUCCEEDED]
    assert _job(transaction, job_id).result == {"attempt": 2}


async def test_the_failure_hook_of_a_kind_runs_once_when_a_job_fails_for_good(
    transaction: TransactionFactory,
) -> None:
    told: list[tuple[str, JobStatus]] = []

    def hook(session: Session, job: schemas.Job) -> None:
        told.append((job.id, JobStatus(session.get_one(Job, job.id).status)))

    async def explode(context: JobContext) -> JobOutcome:
        raise RuntimeError("down")

    job_id = _enqueue(transaction, kind="explode", max_attempts=2)
    worker = _worker(transaction, {"explode": explode}, on_failed={"explode": hook})

    await worker.run_once()
    assert told == []
    await worker.run_once()

    assert told == [(job_id, JobStatus.FAILED)]


async def test_a_kind_without_a_failure_hook_fails_as_before(
    transaction: TransactionFactory,
) -> None:
    def hook(session: Session, job: schemas.Job) -> None:
        raise AssertionError("another kind's hook")

    job_id = _enqueue(transaction, kind="mystery")

    await _worker(transaction, {}, on_failed={"other": hook}).run_once()

    assert _job(transaction, job_id).status is JobStatus.FAILED


async def test_a_failure_hook_that_breaks_is_logged_and_the_job_stays_failed(
    transaction: TransactionFactory, captured: Captured
) -> None:
    def hook(session: Session, job: schemas.Job) -> None:
        session.execute(select(Job.id))
        raise RuntimeError("hook fault")

    job_id = _enqueue(transaction, kind="mystery")

    await _worker(transaction, {}, on_failed={"mystery": hook}).run_once()

    assert _job(transaction, job_id).status is JobStatus.FAILED
    (failure,) = [line for line in captured.lines() if line["event"] == "job.failure_hook_failed"]
    assert failure["job_id"] == job_id
    assert "hook fault" in failure["traceback"]


async def test_a_job_reclaimed_for_the_last_time_runs_its_failure_hook(
    transaction: TransactionFactory,
) -> None:
    told: list[str] = []
    clock = Clock()
    with transaction() as session:
        queue = JobQueue(session, clock=clock)
        job_id = queue.enqueue(kind="abandoned", max_attempts=1).id
        queue.claim(worker_id="dead-worker")
    clock.advance(DEFAULT_LEASE + timedelta(seconds=1))

    _worker(
        transaction, {}, clock=clock, on_failed={"abandoned": lambda _s, job: told.append(job.id)}
    ).recover()

    assert told == [job_id]


async def test_run_until_idle_drains_the_queue_up_to_a_limit(
    transaction: TransactionFactory,
) -> None:
    for _ in range(3):
        _enqueue(transaction, kind="echo")
    worker = _worker(transaction, {"echo": _succeed})

    assert len(await worker.run_until_idle(limit=2)) == 2
    assert len(await worker.run_until_idle()) == 1


# ---------------------------------------------------------------- no long transaction


async def test_another_connection_can_write_while_a_handler_is_in_the_model_call(
    file_engine: Engine, transaction: TransactionFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The reason a handler is given a context rather than a session.

    The handler reads in one short transaction, then waits on a "model call"
    with none open. While it waits, a second engine — a second process, as far
    as SQLite can tell — takes the write lock and commits. Were the worker
    holding a transaction across the call, that write would wait out the busy
    timeout and be refused.
    """
    monkeypatch.setattr("groundscribe.db.BUSY_TIMEOUT_MS", 500)
    other_process = create_engine(file_engine.url.render_as_string(hide_password=False))
    in_model_call = asyncio.Event()
    model_answered = asyncio.Event()

    async def slow(context: JobContext) -> JobOutcome:
        with context.transaction() as session:
            claimed_by = session.get_one(Job, context.job.id).claimed_by
        in_model_call.set()
        await model_answered.wait()
        with context.transaction() as session:
            others = session.scalars(select(Job.kind).where(Job.kind == "autosave")).all()
        return JobOutcome(result={"claimed_by": claimed_by, "saw": others})

    job_id = _enqueue(transaction, kind="slow")
    running = asyncio.create_task(_worker(transaction, {"slow": slow}).run_once())
    await asyncio.wait_for(in_model_call.wait(), timeout=5)

    saved = _enqueue(transactions(other_process), kind="autosave")

    model_answered.set()
    done = await asyncio.wait_for(running, timeout=5)
    other_process.dispose()

    assert done is not None and done.status is JobStatus.SUCCEEDED
    assert done.result == {"claimed_by": "w1", "saw": ["autosave"]}
    assert _job(transaction, saved).status is JobStatus.PENDING
    assert _job(transaction, job_id).status is JobStatus.SUCCEEDED


@pytest.mark.usefixtures("sqlite_only")
async def test_a_write_held_open_across_the_call_would_have_been_refused(
    file_engine: Engine, transaction: TransactionFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The control for the test above: the contention it rules out is real."""
    monkeypatch.setattr("groundscribe.db.BUSY_TIMEOUT_MS", 200)
    other_process = create_engine(file_engine.url.render_as_string(hide_password=False))

    with transaction() as session:
        JobQueue(session).enqueue(kind="held")
        with pytest.raises(OperationalError, match="locked"):
            _enqueue(transactions(other_process), kind="autosave")

    other_process.dispose()


# ---------------------------------------------------------------- liveness


def _manual_sleep() -> tuple[
    Callable[[float], Awaitable[None]], asyncio.Queue[float], asyncio.Event
]:
    """A sleep that reports each call and returns only when released."""
    slept: asyncio.Queue[float] = asyncio.Queue()
    release = asyncio.Event()

    async def sleep(seconds: float) -> None:
        await slept.put(seconds)
        await release.wait()
        release.clear()

    return sleep, slept, release


async def test_the_heartbeat_keeps_a_long_job_past_its_lease(
    transaction: TransactionFactory,
) -> None:
    clock = Clock()
    sleep, slept, beat = _manual_sleep()
    finish = asyncio.Event()

    async def long_job(context: JobContext) -> JobOutcome:
        await finish.wait()
        return JobOutcome(result={"cancelled": context.cancelled()})

    job_id = _enqueue(transaction, kind="long")
    worker = _worker(
        transaction, {"long": long_job}, clock=clock, sleep=sleep, heartbeat_seconds=30.0
    )
    running = asyncio.create_task(worker.run_once())

    # Three leases' worth of time passes, a beat landing inside each.
    for _ in range(4):
        assert await asyncio.wait_for(slept.get(), timeout=5) == 30.0
        clock.advance(DEFAULT_LEASE - timedelta(seconds=30))
        beat.set()
    await asyncio.wait_for(slept.get(), timeout=5)

    assert worker.recover() == ()
    assert _job(transaction, job_id).status is JobStatus.RUNNING

    finish.set()
    done = await asyncio.wait_for(running, timeout=5)
    assert done is not None and done.status is JobStatus.SUCCEEDED
    assert done.result == {"cancelled": False}


async def test_without_a_heartbeat_the_same_job_is_reclaimed(
    transaction: TransactionFactory,
) -> None:
    clock = Clock()
    with transaction() as session:
        queue = JobQueue(session, clock=clock)
        job_id = queue.enqueue(kind="abandoned").id
        queue.claim(worker_id="dead-worker")
    clock.advance(DEFAULT_LEASE + timedelta(seconds=1))

    reclaimed = _worker(transaction, {}, clock=clock).recover()

    assert [job.id for job in reclaimed] == [job_id]
    assert reclaimed[0].error_type == WORKER_LOST
    assert _events(transaction, job_id) == [("job.reclaimed", {"error_type": WORKER_LOST})]


async def test_a_heartbeat_that_finds_the_job_gone_stops_beating(
    transaction: TransactionFactory,
) -> None:
    sleep, slept, beat = _manual_sleep()
    finish = asyncio.Event()

    async def long_job(_context: JobContext) -> JobOutcome:
        await finish.wait()
        return JobOutcome()

    job_id = _enqueue(transaction, kind="long")
    running = asyncio.create_task(_worker(transaction, {"long": long_job}, sleep=sleep).run_once())
    await asyncio.wait_for(slept.get(), timeout=5)
    with transaction() as session:
        JobQueue(session).cancel(session.get_one(Job, job_id))

    beat.set()
    finish.set()
    done = await asyncio.wait_for(running, timeout=5)

    assert slept.empty()
    assert done is not None and done.status is JobStatus.CANCELLED


async def test_a_heartbeat_survives_a_busy_database(
    transaction: TransactionFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    sleep, slept, beat = _manual_sleep()
    finish = asyncio.Event()
    refused = 0
    real = JobQueue.heartbeat

    def flaky(self: JobQueue, job_id: str, *, worker_id: str) -> bool:
        nonlocal refused
        if refused == 0:
            refused += 1
            raise OperationalError("UPDATE jobs", {}, Exception("database is locked"))
        return real(self, job_id, worker_id=worker_id)

    monkeypatch.setattr(JobQueue, "heartbeat", flaky)

    async def long_job(_context: JobContext) -> JobOutcome:
        await finish.wait()
        return JobOutcome()

    _enqueue(transaction, kind="long")
    running = asyncio.create_task(_worker(transaction, {"long": long_job}, sleep=sleep).run_once())
    for _ in range(2):
        await asyncio.wait_for(slept.get(), timeout=5)
        beat.set()
    await asyncio.wait_for(slept.get(), timeout=5)

    finish.set()
    done = await asyncio.wait_for(running, timeout=5)
    assert done is not None and done.status is JobStatus.SUCCEEDED


# ---------------------------------------------------------------- cancellation


async def test_a_cancelled_job_is_seen_by_its_handler_and_stays_cancelled(
    transaction: TransactionFactory,
) -> None:
    started = asyncio.Event()
    proceed = asyncio.Event()
    seen: list[bool] = []

    async def polite(context: JobContext) -> JobOutcome:
        seen.append(context.cancelled())
        started.set()
        await proceed.wait()
        seen.append(context.cancelled())
        return JobOutcome(result={"should": "be discarded"})

    job_id = _enqueue(transaction, kind="polite")
    running = asyncio.create_task(_worker(transaction, {"polite": polite}).run_once())
    await asyncio.wait_for(started.wait(), timeout=5)
    with transaction() as session:
        JobQueue(session).cancel(session.get_one(Job, job_id))
    proceed.set()
    done = await asyncio.wait_for(running, timeout=5)

    assert seen == [False, True]
    assert done is not None and done.status is JobStatus.CANCELLED
    assert done.result == {}
    assert [name for name, _ in _events(transaction, job_id)] == ["job.claimed"]


async def test_a_failure_after_cancellation_does_not_overwrite_it(
    transaction: TransactionFactory,
) -> None:
    async def cancelled_then_raises(context: JobContext) -> JobOutcome:
        with context.transaction() as session:
            JobQueue(session).cancel(session.get_one(Job, context.job.id))
        raise RuntimeError("stopping because cancelled")

    job_id = _enqueue(transaction, kind="c")

    done = await _worker(transaction, {"c": cancelled_then_raises}).run_once()

    assert done is not None and done.status is JobStatus.CANCELLED
    assert done.error_type is None
    assert [name for name, _ in _events(transaction, job_id)] == ["job.claimed"]


# ---------------------------------------------------------------- the long-running loop


async def test_run_forever_recovers_at_start_runs_jobs_and_stops_when_asked(
    transaction: TransactionFactory,
) -> None:
    clock = Clock()
    with transaction() as session:
        queue = JobQueue(session, clock=clock)
        abandoned = queue.enqueue(kind="echo", max_attempts=2).id
        queue.claim(worker_id="dead-worker")
    clock.advance(DEFAULT_LEASE + timedelta(seconds=1))
    queued = _enqueue(transaction, kind="echo")

    worker = _worker(transaction, {"echo": _succeed}, clock=clock)
    loop = asyncio.create_task(worker.run_forever(poll_seconds=0.01, install_signal_handlers=False))
    for _ in range(500):
        await asyncio.sleep(0.01)
        if all(_job(transaction, j).status is JobStatus.SUCCEEDED for j in (abandoned, queued)):
            break
    worker.stop()
    await asyncio.wait_for(loop, timeout=5)

    assert _job(transaction, abandoned).status is JobStatus.SUCCEEDED
    assert _job(transaction, queued).status is JobStatus.SUCCEEDED
    assert _job(transaction, abandoned).attempts == 2


async def test_run_forever_recovers_periodically(transaction: TransactionFactory) -> None:
    clock = Clock()
    worker = _worker(transaction, {"echo": _succeed}, clock=clock)
    loop = asyncio.create_task(
        worker.run_forever(poll_seconds=0.01, recover_seconds=0.02, install_signal_handlers=False)
    )
    await asyncio.sleep(0.05)

    with transaction() as session:
        queue = JobQueue(session, clock=clock)
        job_id = queue.enqueue(kind="echo", max_attempts=2).id
        queue.claim(worker_id="dead-worker")
    clock.advance(DEFAULT_LEASE + timedelta(seconds=1))

    for _ in range(500):
        await asyncio.sleep(0.01)
        if _job(transaction, job_id).status is JobStatus.SUCCEEDED:
            break
    worker.stop()
    await asyncio.wait_for(loop, timeout=5)

    assert _job(transaction, job_id).status is JobStatus.SUCCEEDED


async def test_sigterm_lets_the_job_in_hand_finish(transaction: TransactionFactory) -> None:
    started = asyncio.Event()
    finish = asyncio.Event()

    async def in_flight(_context: JobContext) -> JobOutcome:
        started.set()
        await finish.wait()
        return JobOutcome(result={"finished": True})

    job_id = _enqueue(transaction, kind="in_flight")
    waiting = _enqueue(transaction, kind="in_flight")
    loop = asyncio.create_task(
        _worker(transaction, {"in_flight": in_flight}).run_forever(poll_seconds=0.01)
    )
    await asyncio.wait_for(started.wait(), timeout=5)

    os.kill(os.getpid(), signal.SIGTERM)
    await asyncio.sleep(0.05)
    assert not loop.done()
    finish.set()
    await asyncio.wait_for(loop, timeout=5)

    assert _job(transaction, job_id).result == {"finished": True}
    assert _job(transaction, waiting).status is JobStatus.PENDING


async def test_a_second_signal_interrupts_the_job_and_hands_it_back(
    transaction: TransactionFactory,
) -> None:
    started = asyncio.Event()

    async def endless(_context: JobContext) -> JobOutcome:
        started.set()
        await asyncio.Event().wait()
        return JobOutcome()

    job_id = _enqueue(transaction, kind="endless")
    loop = asyncio.create_task(
        _worker(transaction, {"endless": endless}).run_forever(poll_seconds=0.01)
    )
    await asyncio.wait_for(started.wait(), timeout=5)

    os.kill(os.getpid(), signal.SIGINT)
    await asyncio.sleep(0.05)
    os.kill(os.getpid(), signal.SIGINT)
    await asyncio.wait_for(loop, timeout=5)

    job = _job(transaction, job_id)
    assert job.status is JobStatus.PENDING
    assert job.attempts == 0
    assert _events(transaction, job_id)[-1][0] == "job.released"


async def test_cancelling_the_loop_from_outside_is_not_swallowed(
    transaction: TransactionFactory,
) -> None:
    started = asyncio.Event()

    async def endless(_context: JobContext) -> JobOutcome:
        started.set()
        await asyncio.Event().wait()
        return JobOutcome()

    job_id = _enqueue(transaction, kind="endless")
    loop = asyncio.create_task(
        _worker(transaction, {"endless": endless}).run_forever(install_signal_handlers=False)
    )
    await asyncio.wait_for(started.wait(), timeout=5)

    loop.cancel()
    with pytest.raises(asyncio.CancelledError):
        await loop

    assert _job(transaction, job_id).status is JobStatus.PENDING


async def test_a_busy_database_does_not_end_the_loop(
    transaction: TransactionFactory, monkeypatch: pytest.MonkeyPatch
) -> None:
    refused = 0
    real = JobQueue.claim

    def flaky(self: JobQueue, *, worker_id: str) -> Job | None:
        nonlocal refused
        if refused < 2:
            refused += 1
            raise OperationalError("SELECT", {}, Exception("database is locked"))
        return real(self, worker_id=worker_id)

    monkeypatch.setattr(JobQueue, "claim", flaky)
    job_id = _enqueue(transaction, kind="echo")
    worker = _worker(transaction, {"echo": _succeed})
    loop = asyncio.create_task(worker.run_forever(poll_seconds=0.01, install_signal_handlers=False))

    for _ in range(500):
        await asyncio.sleep(0.01)
        if _job(transaction, job_id).status is JobStatus.SUCCEEDED:
            break
    worker.stop()
    await asyncio.wait_for(loop, timeout=5)

    assert refused == 2
    assert _job(transaction, job_id).status is JobStatus.SUCCEEDED


# ---------------------------------------------------------------- several jobs at once


def _concurrent(
    transaction: TransactionFactory, handlers: dict[str, JobHandler], jobs: int, **kwargs: object
) -> Worker:
    return _worker(transaction, handlers, concurrency=jobs, **kwargs)


async def _until(condition: Callable[[], bool]) -> None:
    for _ in range(500):
        if condition():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("it did not happen")


async def test_two_jobs_run_at_the_same_time(transaction: TransactionFactory) -> None:
    started = {"a": asyncio.Event(), "b": asyncio.Event()}

    async def meet(context: JobContext) -> JobOutcome:
        mine, theirs = ("a", "b") if context.job.payload["me"] == "a" else ("b", "a")
        started[mine].set()
        # Neither job can finish until the other has started: one at a time would never end.
        await asyncio.wait_for(started[theirs].wait(), timeout=5)
        return JobOutcome(result={"met": theirs})

    first = _enqueue(transaction, kind="meet", payload={"me": "a"})
    second = _enqueue(transaction, kind="meet", payload={"me": "b"})
    worker = _concurrent(transaction, {"meet": meet}, 2)
    loop = asyncio.create_task(worker.run_forever(poll_seconds=0.01, install_signal_handlers=False))

    await _until(
        lambda: all(_job(transaction, j).status is JobStatus.SUCCEEDED for j in (first, second))
    )
    worker.stop()
    await asyncio.wait_for(loop, timeout=5)

    assert _job(transaction, first).result == {"met": "b"}
    assert _job(transaction, second).result == {"met": "a"}


async def test_a_slow_job_does_not_delay_a_fast_one(transaction: TransactionFactory) -> None:
    release = asyncio.Event()

    async def slow(_context: JobContext) -> JobOutcome:
        await release.wait()
        return JobOutcome(result={"slow": True})

    slow_id = _enqueue(transaction, kind="slow")
    fast_ids = [_enqueue(transaction, kind="echo") for _ in range(3)]
    worker = _concurrent(transaction, {"slow": slow, "echo": _succeed}, 2)
    loop = asyncio.create_task(worker.run_forever(poll_seconds=0.01, install_signal_handlers=False))

    await _until(lambda: all(_job(transaction, j).status is JobStatus.SUCCEEDED for j in fast_ids))

    assert _job(transaction, slow_id).status is JobStatus.RUNNING
    release.set()
    await _until(lambda: _job(transaction, slow_id).status is JobStatus.SUCCEEDED)
    worker.stop()
    await asyncio.wait_for(loop, timeout=5)


async def test_no_more_jobs_run_at_once_than_the_worker_was_given(
    transaction: TransactionFactory,
) -> None:
    running = 0
    most = 0
    release = asyncio.Event()

    async def counted(_context: JobContext) -> JobOutcome:
        nonlocal running, most
        running += 1
        most = max(most, running)
        await release.wait()
        running -= 1
        return JobOutcome()

    ids = [_enqueue(transaction, kind="counted") for _ in range(6)]
    worker = _concurrent(transaction, {"counted": counted}, 3)
    loop = asyncio.create_task(worker.run_forever(poll_seconds=0.01, install_signal_handlers=False))

    await _until(lambda: running == 3)
    await asyncio.sleep(0.05)
    assert running == 3
    release.set()
    await _until(lambda: all(_job(transaction, j).status is JobStatus.SUCCEEDED for j in ids))
    worker.stop()
    await asyncio.wait_for(loop, timeout=5)

    assert most == 3


async def test_every_job_is_claimed_and_run_exactly_once_by_slots_that_race(
    transaction: TransactionFactory,
) -> None:
    ran: list[str] = []

    async def record(context: JobContext) -> JobOutcome:
        ran.append(context.job.id)
        await asyncio.sleep(0)
        return JobOutcome()

    ids = [_enqueue(transaction, kind="record") for _ in range(30)]
    worker = _concurrent(transaction, {"record": record}, 4)
    loop = asyncio.create_task(worker.run_forever(poll_seconds=0.01, install_signal_handlers=False))

    await _until(lambda: all(_job(transaction, j).status is JobStatus.SUCCEEDED for j in ids))
    worker.stop()
    await asyncio.wait_for(loop, timeout=5)

    assert sorted(ran) == sorted(ids)
    assert {_job(transaction, j).attempts for j in ids} == {1}


async def test_with_one_slot_the_second_job_waits_for_the_first(
    transaction: TransactionFactory,
) -> None:
    release = asyncio.Event()
    started: list[str] = []

    async def hold(context: JobContext) -> JobOutcome:
        started.append(context.job.payload["name"])
        await release.wait()
        return JobOutcome()

    _enqueue(transaction, kind="hold", payload={"name": "first"})
    second = _enqueue(transaction, kind="hold", payload={"name": "second"})
    worker = _worker(transaction, {"hold": hold})
    loop = asyncio.create_task(worker.run_forever(poll_seconds=0.01, install_signal_handlers=False))

    await _until(lambda: started == ["first"])
    await asyncio.sleep(0.05)
    assert (started, _job(transaction, second).status) == (["first"], JobStatus.PENDING)
    release.set()
    await _until(lambda: _job(transaction, second).status is JobStatus.SUCCEEDED)
    worker.stop()
    await asyncio.wait_for(loop, timeout=5)

    assert started == ["first", "second"]


async def test_a_worker_must_run_at_least_one_job(transaction: TransactionFactory) -> None:
    with pytest.raises(ValueError, match="at least one"):
        _worker(transaction, {}, concurrency=0)


async def test_cancelling_one_job_leaves_the_other_running(
    transaction: TransactionFactory,
) -> None:
    release = asyncio.Event()
    started = asyncio.Event()
    seen: dict[str, bool] = {}

    async def wait_then_look(context: JobContext) -> JobOutcome:
        started.set()
        await release.wait()
        seen[context.job.payload["name"]] = context.cancelled()
        return JobOutcome()

    doomed = _enqueue(transaction, kind="look", payload={"name": "doomed"})
    kept = _enqueue(transaction, kind="look", payload={"name": "kept"})
    worker = _concurrent(transaction, {"look": wait_then_look}, 2)
    loop = asyncio.create_task(worker.run_forever(poll_seconds=0.01, install_signal_handlers=False))
    await _until(lambda: _job(transaction, kept).status is JobStatus.RUNNING)
    with transaction() as session:
        JobQueue(session).cancel(session.get_one(Job, doomed))

    release.set()
    await _until(lambda: len(seen) == 2)
    worker.stop()
    await asyncio.wait_for(loop, timeout=5)

    assert seen == {"doomed": True, "kept": False}
    assert _job(transaction, doomed).status is JobStatus.CANCELLED
    assert _job(transaction, kept).status is JobStatus.SUCCEEDED


async def test_each_running_job_has_a_heartbeat_of_its_own(
    transaction: TransactionFactory,
) -> None:
    clock = Clock()
    beats: list[str] = []
    release = asyncio.Event()
    real = JobQueue.heartbeat

    def counting(self: JobQueue, job_id: str, *, worker_id: str) -> bool:
        beats.append(job_id)
        return real(self, job_id, worker_id=worker_id)

    async def hold(_context: JobContext) -> JobOutcome:
        await release.wait()
        return JobOutcome()

    async def quick_sleep(seconds: float) -> None:
        await asyncio.sleep(0.01)

    ids = [_enqueue(transaction, kind="hold") for _ in range(2)]
    worker = _concurrent(transaction, {"hold": hold}, 2, clock=clock, sleep=quick_sleep)
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(JobQueue, "heartbeat", counting)
        loop = asyncio.create_task(
            worker.run_forever(poll_seconds=0.01, install_signal_handlers=False)
        )
        await _until(lambda: set(beats) == set(ids))
        release.set()
        await _until(lambda: all(_job(transaction, j).status is JobStatus.SUCCEEDED for j in ids))
        worker.stop()
        await asyncio.wait_for(loop, timeout=5)


async def test_a_stop_lets_every_job_in_hand_finish_and_claims_no_more(
    transaction: TransactionFactory,
) -> None:
    started: list[str] = []
    finish = asyncio.Event()

    async def in_flight(context: JobContext) -> JobOutcome:
        started.append(context.job.id)
        await finish.wait()
        return JobOutcome(result={"finished": True})

    ids = [_enqueue(transaction, kind="in_flight") for _ in range(2)]
    waiting = _enqueue(transaction, kind="in_flight")
    worker = _concurrent(transaction, {"in_flight": in_flight}, 2)
    loop = asyncio.create_task(worker.run_forever(poll_seconds=0.01, install_signal_handlers=False))
    await _until(lambda: len(started) == 2)

    worker.stop()
    await asyncio.sleep(0.05)
    assert not loop.done()
    finish.set()
    await asyncio.wait_for(loop, timeout=5)

    assert [_job(transaction, j).result for j in ids] == [{"finished": True}] * 2
    assert _job(transaction, waiting).status is JobStatus.PENDING


async def test_a_second_stop_hands_every_running_job_back_to_the_queue(
    transaction: TransactionFactory,
) -> None:
    started: list[str] = []

    async def endless(context: JobContext) -> JobOutcome:
        started.append(context.job.id)
        await asyncio.Event().wait()
        return JobOutcome()

    ids = [_enqueue(transaction, kind="endless") for _ in range(2)]
    worker = _concurrent(transaction, {"endless": endless}, 2)
    loop = asyncio.create_task(worker.run_forever(poll_seconds=0.01, install_signal_handlers=False))
    await _until(lambda: len(started) == 2)

    worker.stop()
    await asyncio.sleep(0.05)
    worker.stop()
    await asyncio.wait_for(loop, timeout=5)

    for job_id in ids:
        job = _job(transaction, job_id)
        assert (job.status, job.attempts) == (JobStatus.PENDING, 0)
        assert _events(transaction, job_id)[-1][0] == "job.released"


async def test_cancelling_the_loop_from_outside_hands_every_running_job_back(
    transaction: TransactionFactory,
) -> None:
    started: list[str] = []

    async def endless(context: JobContext) -> JobOutcome:
        started.append(context.job.id)
        await asyncio.Event().wait()
        return JobOutcome()

    ids = [_enqueue(transaction, kind="endless") for _ in range(2)]
    loop = asyncio.create_task(
        _concurrent(transaction, {"endless": endless}, 2).run_forever(install_signal_handlers=False)
    )
    await _until(lambda: len(started) == 2)

    loop.cancel()
    with pytest.raises(asyncio.CancelledError):
        await loop

    assert [_job(transaction, j).status for j in ids] == [JobStatus.PENDING] * 2


async def test_one_failing_job_does_not_stop_the_others(transaction: TransactionFactory) -> None:
    async def explode(_context: JobContext) -> JobOutcome:
        raise RuntimeError("boom")

    bad = _enqueue(transaction, kind="explode")
    good = _enqueue(transaction, kind="echo")
    worker = _concurrent(transaction, {"explode": explode, "echo": _succeed}, 2)
    loop = asyncio.create_task(worker.run_forever(poll_seconds=0.01, install_signal_handlers=False))

    await _until(lambda: _job(transaction, good).status is JobStatus.SUCCEEDED)
    await _until(lambda: _job(transaction, bad).status is JobStatus.FAILED)
    worker.stop()
    await asyncio.wait_for(loop, timeout=5)


def test_a_worker_thread_runs_jobs_at_the_same_time(transaction: TransactionFactory) -> None:
    started = {"a": threading.Event(), "b": threading.Event()}

    async def meet(context: JobContext) -> JobOutcome:
        mine, theirs = ("a", "b") if context.job.payload["me"] == "a" else ("b", "a")
        started[mine].set()
        # Each waits, off the loop, for the other to have started.
        assert await asyncio.to_thread(started[theirs].wait, 5)
        return JobOutcome()

    ids = [_enqueue(transaction, kind="meet", payload={"me": me}) for me in ("a", "b")]
    running = WorkerThread(_concurrent(transaction, {"meet": meet}, 2))

    running.start()
    try:
        deadline = time.monotonic() + 5
        while not all(_job(transaction, j).status is JobStatus.SUCCEEDED for j in ids):
            assert time.monotonic() < deadline
            time.sleep(0.01)
    finally:
        running.stop()

    assert running.join(timeout=5)


# ---------------------------------------------------------------- a thread of its own


def test_a_worker_thread_runs_jobs_and_stops_when_asked(transaction: TransactionFactory) -> None:
    job_id = _enqueue(transaction, kind="echo")
    running = WorkerThread(_worker(transaction, {"echo": _succeed}))

    running.start()
    try:
        deadline = time.monotonic() + 5
        while _job(transaction, job_id).status is not JobStatus.SUCCEEDED:
            assert time.monotonic() < deadline
            time.sleep(0.01)
    finally:
        running.stop()

    assert running.join(timeout=5)


def test_a_worker_thread_that_dies_says_so(captured: Captured) -> None:
    def broken() -> AbstractContextManager[Session]:
        raise RuntimeError("no database here")

    running = WorkerThread(_worker(broken, {}))

    running.start()

    assert running.join(timeout=5)
    assert "worker.crashed" in captured.events()
    running.stop()  # nothing left to stop, and nothing raised
