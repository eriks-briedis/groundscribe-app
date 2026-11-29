"""The progress stream: stored events framed by the job's status, resumable by position."""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Iterator
from contextlib import contextmanager

import pytest
from sqlalchemy.orm import Session

from groundscribe.db import TransactionFactory
from groundscribe.jobs.events import JobEventStream, ProgressEvent
from groundscribe.jobs.models import Job
from groundscribe.jobs.queue import JobQueue


def _enqueue(transaction: TransactionFactory) -> str:
    with transaction() as session:
        return JobQueue(session).enqueue(kind="check_claims").id


def _emit(transaction: TransactionFactory, job_id: str, event_type: str, **payload: object) -> None:
    with transaction() as session:
        JobQueue(session).append_event(job_id, event_type, payload)


def _finish(transaction: TransactionFactory, job_id: str, **result: object) -> None:
    with transaction() as session:
        queue = JobQueue(session)
        queue.claim(worker_id="w1")
        queue.complete(job_id, worker_id="w1", result=result)


async def _collect(stream: JobEventStream, job_id: str, *, after: int = -1) -> list[ProgressEvent]:
    return [event async for event in stream.stream(job_id, after=after)]


async def _no_sleep(_seconds: float) -> None:
    raise AssertionError("a finished job should not be polled")


async def test_a_finished_job_streams_its_history_between_two_status_frames(
    transaction: TransactionFactory,
) -> None:
    job_id = _enqueue(transaction)
    _emit(transaction, job_id, "job.claimed")
    _emit(transaction, job_id, "progress", done=1, of=2)
    _finish(transaction, job_id, checked=2)

    events = await _collect(JobEventStream(transaction, sleep=_no_sleep), job_id)

    assert [event.event for event in events] == [
        "job.status",
        "job.claimed",
        "progress",
        "job.status",
    ]
    assert [event.sequence for event in events] == [None, 0, 1, None]
    assert events[2].data["payload"] == {"done": 1, "of": 2}
    assert events[2].data["type"] == "progress"
    assert events[-1].data == {
        "job_id": job_id,
        "kind": "check_claims",
        "status": "succeeded",
        "terminal": True,
        "result": {"checked": 2},
    }


async def test_a_running_job_is_followed_until_it_ends(transaction: TransactionFactory) -> None:
    job_id = _enqueue(transaction)
    _emit(transaction, job_id, "job.claimed")
    polls = 0

    async def worker_makes_progress(seconds: float) -> None:
        nonlocal polls
        polls += 1
        assert seconds == 0.25
        if polls == 1:
            _emit(transaction, job_id, "progress", done=1)
        else:
            _emit(transaction, job_id, "job.completed")
            _finish(transaction, job_id)

    stream = JobEventStream(transaction, poll_seconds=0.25, sleep=worker_makes_progress)
    events = await _collect(stream, job_id)

    assert [event.event for event in events] == [
        "job.status",
        "job.claimed",
        "progress",
        "job.completed",
        "job.status",
    ]
    assert events[0].data["status"] == "pending"
    assert events[0].data["terminal"] is False
    assert polls == 2


async def test_a_reconnecting_client_resumes_after_what_it_saw(
    transaction: TransactionFactory,
) -> None:
    job_id = _enqueue(transaction)
    for name in ("one", "two", "three"):
        _emit(transaction, job_id, name)
    _finish(transaction, job_id)

    events = await _collect(JobEventStream(transaction, sleep=_no_sleep), job_id, after=1)

    assert [event.event for event in events] == ["job.status", "three", "job.status"]


async def test_a_failed_job_reports_its_error(transaction: TransactionFactory) -> None:
    job_id = _enqueue(transaction)
    with transaction() as session:
        queue = JobQueue(session)
        queue.claim(worker_id="w1")
        queue.fail(job_id, worker_id="w1", error_type="Boom", error_message="it broke")

    events = await _collect(JobEventStream(transaction, sleep=_no_sleep), job_id)

    assert events[-1].data["status"] == "failed"
    assert (events[-1].data["error_type"], events[-1].data["error_message"]) == ("Boom", "it broke")


async def test_the_error_is_worded_as_the_watcher_asks_in_the_frames_and_the_failed_event(
    transaction: TransactionFactory,
) -> None:
    job_id = _enqueue(transaction)
    with transaction() as session:
        queue = JobQueue(session)
        queue.claim(worker_id="w1")
        queue.append_event(job_id, "job.failed", {"error_message": "private detail"})
        queue.fail(job_id, worker_id="w1", error_type="Boom", error_message="private detail")

    stream = JobEventStream(transaction, sleep=_no_sleep, describe_failure=lambda job: "Try again.")
    events = await _collect(stream, job_id)

    assert events[0].data["error_message"] == events[-1].data["error_message"] == "Try again."
    assert events[1].data["payload"] == {"error_message": "Try again."}
    assert "private detail" not in json.dumps([event.data for event in events])


async def test_an_unknown_job_is_an_empty_stream(transaction: TransactionFactory) -> None:
    assert await _collect(JobEventStream(transaction, sleep=_no_sleep), "no-such-job") == []


async def test_a_job_deleted_mid_stream_ends_the_stream(transaction: TransactionFactory) -> None:
    job_id = _enqueue(transaction)

    async def delete_the_job(_seconds: float) -> None:
        with transaction() as session:
            session.delete(session.get_one(Job, job_id))

    events = await _collect(JobEventStream(transaction, sleep=delete_the_job), job_id)

    assert [event.event for event in events] == ["job.status"]


@pytest.mark.parametrize(
    ("event", "encoded"),
    [
        (
            ProgressEvent(event="progress", data={"done": 1}, sequence=4),
            'id: 4\nevent: progress\ndata: {"done": 1}\n\n',
        ),
        (ProgressEvent(event="job.status"), "event: job.status\ndata: {}\n\n"),
    ],
)
def test_frames_encode_as_server_sent_events(event: ProgressEvent, encoded: str) -> None:
    assert event.encode() == encoded


async def test_reading_events_does_not_hold_up_the_event_loop(
    transaction: TransactionFactory,
) -> None:
    job_id = _enqueue(transaction)
    _finish(transaction, job_id)

    @contextmanager
    def slow_transaction() -> Iterator[Session]:
        time.sleep(0.3)
        with transaction() as session:
            yield session

    async def longest_stall() -> float:
        loop = asyncio.get_running_loop()
        longest, last = 0.0, loop.time()
        while True:
            await asyncio.sleep(0.01)
            now = loop.time()
            longest, last = max(longest, now - last), now
            if reading.done():
                return longest

    reading = asyncio.ensure_future(
        _collect(JobEventStream(slow_transaction, sleep=_no_sleep), job_id)
    )

    assert await longest_stall() < 0.15
    assert len(await reading) == 2


async def test_a_stream_ends_once_its_watcher_may_no_longer_watch(
    transaction: TransactionFactory,
) -> None:
    job_id = _enqueue(transaction)
    answers = iter([True, False])

    async def no_wait(_seconds: float) -> None:
        return None

    stream = JobEventStream(
        transaction, sleep=no_wait, may_watch=lambda: next(answers), recheck_seconds=0
    )

    events = await asyncio.wait_for(_collect(stream, job_id), timeout=5)

    assert [event.event for event in events] == ["job.status"]
    assert next(answers, None) is None
