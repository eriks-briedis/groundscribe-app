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
from groundscribe.api.deps import CurrentUser, ReadSessionDep, RuntimeDep
from groundscribe.api.schemas import JobOut
from groundscribe.jobs.events import JobEventStream
from groundscribe.jobs.models import Job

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
    user: CurrentUser,
    session: ReadSessionDep,
    runtime: RuntimeDep,
    last_event_id: Annotated[int, Header(alias="Last-Event-ID")] = -1,
) -> StreamingResponse:
    """Stream one of the signed-in user's jobs, resuming after ``Last-Event-ID``."""
    load_owned(session, Job, job_id, owner=user, what="job")

    async def frames() -> AsyncIterator[str]:
        stream = JobEventStream(runtime.read_transaction)
        async for event in stream.stream(job_id, after=last_event_id):
            yield event.encode()

    return StreamingResponse(
        frames(), media_type="text/event-stream", headers={"Cache-Control": "no-cache"}
    )


__all__ = ["router"]
