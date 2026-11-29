"""A user's own background jobs: their state, and their progress as it happens.

A job is loaded for its owner or reported as not found. A job with no owner is
the system's and is nobody's to read.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Header
from fastapi.responses import StreamingResponse

from groundscribe.accounts.ownership import load_owned
from groundscribe.accounts.sessions import session_is_live
from groundscribe.api.deps import CurrentUser, IdentityDep, ReadSessionDep, RuntimeDep
from groundscribe.api.job_failures import failure_for_the_writer
from groundscribe.api.schemas import JobOut
from groundscribe.jobs.events import DEFAULT_RECHECK_SECONDS, JobEventStream
from groundscribe.jobs.models import Job

#: How often an open stream checks that the session it was opened with still
#: stands. A stream is one long response, so the access check never sees it again.
SESSION_RECHECK_SECONDS = DEFAULT_RECHECK_SECONDS

router = APIRouter(prefix="/jobs", tags=["jobs"])


@router.get("/{job_id}", operation_id="get_job")
def get_job(job_id: str, user: CurrentUser, session: ReadSessionDep) -> JobOut:
    """One of the signed-in user's jobs."""
    return JobOut.model_validate(load_owned(session, Job, job_id, owner=user, what="job"))


@router.get(
    "/{job_id}/events",
    operation_id="stream_job_events",
    response_class=StreamingResponse,
    responses={
        200: {
            "description": "The job's progress, as server-sent events, until it ends.",
            "content": {"text/event-stream": {"schema": {"type": "string"}}},
        }
    },
)
def stream_job_events(
    job_id: str,
    identity: IdentityDep,
    session: ReadSessionDep,
    runtime: RuntimeDep,
    last_event_id: Annotated[int, Header(alias="Last-Event-ID")] = -1,
) -> StreamingResponse:
    """Stream one of the signed-in user's jobs, resuming after ``Last-Event-ID``.

    The stream ends when the job does, or when the session it was opened with
    is revoked, expires or loses its account.
    """
    load_owned(session, Job, job_id, owner=identity.user, what="job")

    async def frames() -> AsyncIterator[str]:
        stream = JobEventStream(
            runtime.read_transaction,
            may_watch=lambda: session_is_live(runtime, identity.session_id),
            recheck_seconds=SESSION_RECHECK_SECONDS,
            describe_failure=failure_for_the_writer,
        )
        async for event in stream.stream(job_id, after=last_event_id):
            yield event.encode()

    return StreamingResponse(frames(), media_type="text/event-stream")


__all__ = ["router"]
