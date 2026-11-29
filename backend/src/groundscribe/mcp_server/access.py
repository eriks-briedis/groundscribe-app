"""What every tool starts with: who is calling, which project is theirs, and how a refusal is told.

The caller is whoever the guard in :mod:`groundscribe.api.app` established from
the access key, left on the request. A tool that finds nobody there refuses, so
an application built without the guard stays closed, as the routes do.
"""

from __future__ import annotations

from collections.abc import Callable

from fastapi.concurrency import run_in_threadpool
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from groundscribe.accounts.access_keys import KeyIdentity
from groundscribe.accounts.errors import AccountError, NotFound
from groundscribe.accounts.models import User
from groundscribe.accounts.ownership import load_owned
from groundscribe.db import BUSY_DETAIL, is_contention
from groundscribe.projects.models import Project
from groundscribe.sources.library import SourceLibrary
from groundscribe.sources.models import Source

NO_KEY = (
    "No access key was sent. Send one as 'Authorization: Bearer gsk_…'; "
    "the writer makes it in Settings, under Access keys."
)
UNKNOWN_PROJECT = "No project with that id. Call list_projects."
UNKNOWN_SOURCE = "No source with that id in this project. Call list_sources."


def caller(ctx: Context) -> User:
    """The user the request's access key acts for."""
    request = ctx.request_context.request
    identity = getattr(getattr(request, "state", None), "access_key", None)
    if not isinstance(identity, KeyIdentity):
        raise ToolError(NO_KEY)
    return identity.user


def owned_project(session: Session, project_id: str, user: User) -> Project:
    """The user's project; one that is somebody else's is not found, like one that is not there."""
    try:
        return load_owned(session, Project, project_id, owner=user, what="project")
    except NotFound:
        raise NotFound(UNKNOWN_PROJECT) from None


def source_of(library: SourceLibrary, project: Project, source_id: str) -> Source:
    try:
        return library.get(project, source_id)
    except NotFound:
        raise NotFound(UNKNOWN_SOURCE) from None


async def run[ResultT](work: Callable[[], ResultT]) -> ResultT:
    """Do the database work in a thread, as a route's does. A refusal is told as a sentence."""
    try:
        return await run_in_threadpool(work)
    except AccountError as refusal:
        raise ToolError(str(refusal)) from refusal
    except OperationalError as failure:
        if not is_contention(failure):
            raise
        raise ToolError(BUSY_DETAIL) from failure


__all__ = [
    "NO_KEY",
    "UNKNOWN_PROJECT",
    "UNKNOWN_SOURCE",
    "caller",
    "owned_project",
    "run",
    "source_of",
]
