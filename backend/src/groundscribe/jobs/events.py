"""Per-job progress, as a server-sent event stream.

The stream is read from the ``job_events`` table, not published alongside it:
what a client watches live and what is read back later are the same rows.

Around those stored events sit two synthesised frames the table cannot supply:

- an opening ``job.status``, so a client connecting late knows where the job is;
- a closing ``job.status`` when the job reaches a terminal state, because a
  stream that merely stopped is indistinguishable from a network that did.

Every stored event carries its position in the job's history, which is what
SSE's ``Last-Event-ID`` needs: a reconnecting client resumes from what it saw.

Each poll is a short transaction of its own, so a stream left open holds nothing
between reads, and each runs in a worker thread: the stream lives on the
server's event loop, which a database read must never hold up. Sleep is
injected, so tests do not wait on a real clock.

A stream outlives the request that opened it, so the access check made then
says nothing about now. Whoever opens one may pass ``may_watch``, which is asked
again every ``recheck_seconds``; the stream ends when the answer is no.

A job's error is shown as ``describe_failure`` words it (by default as the job
recorded it), in the status frames and in the ``job.failed`` events alike.
"""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator, Awaitable, Callable
from dataclasses import dataclass, field
from typing import Any

from groundscribe.db import TransactionFactory
from groundscribe.jobs.models import Job, JobEvent
from groundscribe.jobs.queue import JobQueue

#: How long to wait between reads. Short enough to feel live, long enough that a
#: browser left open on a finished job is not a load generator.
DEFAULT_POLL_SECONDS = 0.5

#: How often a stream asks whether its watcher may still watch.
DEFAULT_RECHECK_SECONDS = 5.0

Sleeper = Callable[[float], Awaitable[None]]

#: How a job's error is worded for whoever watches the stream.
FailureWords = Callable[[Job], str | None]


def _as_recorded(job: Job) -> str | None:
    return job.error_message


@dataclass(frozen=True)
class ProgressEvent:
    """One frame of the stream, ready to be encoded for ``text/event-stream``.

    ``sequence`` becomes the SSE ``id``. Synthesised status frames are not part
    of the job's history, so they carry none and a reconnecting client resumes
    from the last *stored* event instead.
    """

    event: str
    data: dict[str, Any] = field(default_factory=dict)
    sequence: int | None = None

    def encode(self) -> str:
        """The wire format an ``EventSource`` reads."""
        lines = []
        if self.sequence is not None:
            lines.append(f"id: {self.sequence}")
        lines.append(f"event: {self.event}")
        lines.append(f"data: {json.dumps(self.data)}")
        return "\n".join(lines) + "\n\n"


class JobEventStream:
    """Reads a job's stored events, and keeps reading until the job ends."""

    def __init__(
        self,
        transaction: TransactionFactory,
        *,
        poll_seconds: float = DEFAULT_POLL_SECONDS,
        sleep: Sleeper | None = None,
        may_watch: Callable[[], bool] | None = None,
        recheck_seconds: float = DEFAULT_RECHECK_SECONDS,
        describe_failure: FailureWords = _as_recorded,
    ) -> None:
        self._transaction = transaction
        self._poll = poll_seconds
        self._sleep = sleep or asyncio.sleep
        self._may_watch = may_watch
        self._recheck = recheck_seconds
        self._describe = describe_failure

    async def stream(self, job_id: str, *, after: int = -1) -> AsyncGenerator[ProgressEvent, None]:
        """Yield the job's events from ``after`` onwards, ending when it does.

        ``after`` is a sequence number, not a count: the client names the last
        position it saw and everything strictly newer follows. An unknown job
        yields nothing.
        """
        status, events = await asyncio.to_thread(self._read, job_id, after)
        if status is None:
            return
        yield status

        clock = asyncio.get_running_loop().time
        checked = clock()
        cursor = after
        while True:
            for event in events:
                cursor = event.sequence if event.sequence is not None else cursor
                yield event
            if status.data["terminal"]:
                break
            await self._sleep(self._poll)
            if self._may_watch is not None and clock() - checked >= self._recheck:
                if not await asyncio.to_thread(self._may_watch):
                    return
                checked = clock()
            latest, events = await asyncio.to_thread(self._read, job_id, cursor)
            if latest is None:
                return
            status = latest
        yield status

    def _read(self, job_id: str, cursor: int) -> tuple[ProgressEvent | None, list[ProgressEvent]]:
        """The job's state and its events after ``cursor``, from one snapshot.

        Read together so a job seen as finished is seen with every event it
        recorded on the way.
        """
        with self._transaction() as session:
            queue = JobQueue(session)
            job = queue.get(job_id)
            if job is None:
                return None, []
            words = self._describe(job)
            return _status_of(job, words), [
                _from_row(event, words) for event in queue.events_after(job_id, cursor)
            ]


def _status_of(job: Job, words: str | None) -> ProgressEvent:
    """The job's own state, as the frame that opens and closes the stream."""
    data: dict[str, Any] = {
        "job_id": job.id,
        "kind": job.kind,
        "status": job.status.value,
        "terminal": job.status.is_terminal,
    }
    if job.error_type is not None:
        data["error_type"] = job.error_type
        data["error_message"] = words
    if job.status.is_terminal:
        data["result"] = job.result
    return ProgressEvent(event="job.status", data=data)


def _from_row(event: JobEvent, words: str | None) -> ProgressEvent:
    """One stored event, as a frame.

    The payload is nested under its own key rather than merged into the frame,
    so a payload field cannot shadow ``type`` or ``created_at``. The error a
    ``job.failed`` event recorded is replaced by ``words``.
    """
    payload = dict(event.payload)
    if event.type == "job.failed" and "error_message" in payload:
        payload["error_message"] = words
    return ProgressEvent(
        event=event.type,
        sequence=event.sequence,
        data={
            "event_id": event.id,
            "type": event.type,
            "created_at": event.created_at.isoformat(),
            "payload": payload,
        },
    )


__all__ = ["DEFAULT_POLL_SECONDS", "DEFAULT_RECHECK_SECONDS", "JobEventStream", "ProgressEvent"]
