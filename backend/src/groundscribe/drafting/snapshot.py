"""Everything a draft reads, taken in one short transaction.

The model is called for as long as it takes, and no transaction is open
meanwhile, so the draft is written from this picture of the sources.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy.orm import Session

from groundscribe.app.runtime import Runtime
from groundscribe.connections.targets import SavedConnection, read_connection
from groundscribe.drafting.brief import Brief
from groundscribe.drafting.sources import Passage, ready_passages
from groundscribe.projects.models import Project
from groundscribe.sources.enums import SourceRole


@dataclass(frozen=True)
class Snapshot:
    user_id: str
    project_id: str
    #: The passages of the sources that are evidence.
    passages: tuple[Passage, ...]
    #: The passages of the writer's own earlier drafts.
    samples: tuple[Passage, ...]
    #: The saved connection as stored. The client is built from it when the snapshot is done
    #: with, so that no transaction is open while the endpoint's host name is resolved.
    connection: SavedConnection


def take_snapshot(
    session: Session, runtime: Runtime, *, user_id: str, project_id: str | None, brief: Brief
) -> Snapshot | None:
    """The project as the draft reads it, or ``None`` if it is gone or not the user's.

    Raises :class:`~groundscribe.connections.errors.NoModelConnection` if the
    user has no saved connection, and
    :class:`~groundscribe.connections.errors.KeyUnreadable` if its key cannot be read.
    Reads only, and builds no client: it is meant to run in a read transaction.
    """
    project = None if project_id is None else session.get(Project, project_id)
    if project is None or project.user_id != user_id:
        return None
    return Snapshot(
        user_id=user_id,
        project_id=project.id,
        passages=ready_passages(session, project.id, brief.source_ids, SourceRole.SOURCE),
        samples=ready_passages(session, project.id, brief.source_ids, SourceRole.DRAFT),
        connection=read_connection(session, runtime, user_id),
    )


__all__ = ["Snapshot", "take_snapshot"]
