"""The traces of model calls: what was sent to a model, what came back, and what it cost.

Two sets of routes over one implementation (:mod:`groundscribe.api.trace_access`): a
project's, and the signed-in user's own across every project and the work that
belongs to none. Whose they are is decided by the owner of the operation and nothing
else, so an administrator reads their own and nobody else's, and one that belongs to
somebody else is not found.

Traces are kept until they are deleted. Deleting never touches an article, a source, a
claim or a comment.
"""

from __future__ import annotations

from typing import Annotated

from fastapi import APIRouter, Query

from groundscribe.api.deps import CurrentUser, ReadSessionDep, RuntimeDep, SessionDep
from groundscribe.api.project_access import owned_project
from groundscribe.api.trace_access import (
    call_detail,
    operation_detail,
    operation_list,
    traces_of,
)
from groundscribe.api.trace_schemas import CallDetail, OperationDetail, OperationList
from groundscribe.observability.logging import Correlation, event_logger
from groundscribe.provenance.removal import delete_traces
from groundscribe.provenance.traces import TraceScope

project_router = APIRouter(prefix="/projects/{project_id}/traces", tags=["traces"])
settings_router = APIRouter(prefix="/settings/traces", tags=["traces"])

Before = Annotated[str | None, Query(max_length=200)]
Limit = Annotated[int, Query(ge=1, le=100)]
JobFilter = Annotated[str | None, Query(max_length=100)]
ArticleFilter = Annotated[str | None, Query(max_length=100)]

_log = event_logger(__name__)


@project_router.get("", operation_id="list_project_traces")
def list_project_traces(
    project_id: str,
    user: CurrentUser,
    session: ReadSessionDep,
    runtime: RuntimeDep,
    before: Before = None,
    limit: Limit = 50,
    job_id: JobFilter = None,
    article_id: ArticleFilter = None,
) -> OperationList:
    """The operations that worked on the project, newest first, with what their calls add up to.

    A page holds up to `limit` operations (1 to 100, 50 by default). `next` is the `before` of
    the page after it, `null` on the last. `job_id` keeps the operations that ran for that job
    and `article_id` those that worked on that article. Refused with 422 (`before`) when
    `before` is not a `next` this list gave.
    """
    owned_project(session, project_id, user)
    return operation_list(
        traces_of(session, runtime, TraceScope(user.id, project_id)),
        before=before,
        limit=limit,
        job_id=job_id,
        article_id=article_id,
    )


@project_router.get("/{operation_id}", operation_id="get_project_trace")
def get_project_trace(
    project_id: str,
    operation_id: str,
    user: CurrentUser,
    session: ReadSessionDep,
    runtime: RuntimeDep,
) -> OperationDetail:
    """One operation of the project with its calls in the order they were made."""
    owned_project(session, project_id, user)
    return operation_detail(
        traces_of(session, runtime, TraceScope(user.id, project_id)), operation_id
    )


@project_router.get("/{operation_id}/calls/{call_id}", operation_id="get_project_trace_call")
def get_project_trace_call(
    project_id: str,
    operation_id: str,
    call_id: str,
    user: CurrentUser,
    session: ReadSessionDep,
    runtime: RuntimeDep,
) -> CallDetail:
    """One call with the request it sent and the response it got, as stored."""
    owned_project(session, project_id, user)
    return call_detail(
        traces_of(session, runtime, TraceScope(user.id, project_id)), operation_id, call_id
    )


@project_router.delete("", operation_id="delete_project_traces", status_code=204)
def delete_project_traces(
    project_id: str, user: CurrentUser, session: SessionDep, runtime: RuntimeDep
) -> None:
    """Delete the project's operations, their calls and the requests and responses they stored.

    The project, its articles, sources, claims and comments are not touched. An operation that
    is still being written to keeps its record. The stored bytes stay until
    `groundscribe storage prune` collects them. Answers 204 when there was nothing to delete,
    too.
    """
    project = owned_project(session, project_id, user)
    removed = delete_traces(session, TraceScope(user.id, project.id), now=runtime.clock())
    _log.info(
        "traces.deleted", Correlation(user_id=user.id, project_id=project.id), operations=removed
    )


@settings_router.get("", operation_id="list_traces")
def list_traces(
    user: CurrentUser,
    session: ReadSessionDep,
    runtime: RuntimeDep,
    before: Before = None,
    limit: Limit = 50,
    job_id: JobFilter = None,
    article_id: ArticleFilter = None,
) -> OperationList:
    """The signed-in user's operations in every project, and the work that belongs to none.

    Paged and filtered as the project's are.
    """
    return operation_list(
        traces_of(session, runtime, TraceScope(user.id)),
        before=before,
        limit=limit,
        job_id=job_id,
        article_id=article_id,
    )


@settings_router.get("/{operation_id}", operation_id="get_trace")
def get_trace(
    operation_id: str, user: CurrentUser, session: ReadSessionDep, runtime: RuntimeDep
) -> OperationDetail:
    """One of the signed-in user's operations with its calls in the order they were made."""
    return operation_detail(traces_of(session, runtime, TraceScope(user.id)), operation_id)


@settings_router.get("/{operation_id}/calls/{call_id}", operation_id="get_trace_call")
def get_trace_call(
    operation_id: str, call_id: str, user: CurrentUser, session: ReadSessionDep, runtime: RuntimeDep
) -> CallDetail:
    """One call with the request it sent and the response it got, as stored."""
    return call_detail(traces_of(session, runtime, TraceScope(user.id)), operation_id, call_id)


@settings_router.delete("", operation_id="delete_traces", status_code=204)
def delete_all_traces(user: CurrentUser, session: SessionDep, runtime: RuntimeDep) -> None:
    """Delete every operation of the signed-in user that has finished, with their calls.

    That includes the ones of projects that were deleted since. Nothing else is touched.
    """
    removed = delete_traces(session, TraceScope(user.id), now=runtime.clock())
    _log.info("traces.deleted", Correlation(user_id=user.id), operations=removed)


__all__ = ["project_router", "settings_router"]
