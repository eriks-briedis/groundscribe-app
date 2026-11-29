"""A user's projects: create, list, rename, delete."""

from __future__ import annotations

import uuid
from itertools import batched

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from groundscribe.accounts.context import Clock
from groundscribe.accounts.errors import InvalidInput
from groundscribe.accounts.models import User
from groundscribe.domain.models import ArtifactSnapshot
from groundscribe.importing.models import StagedImport
from groundscribe.importing.staging import staged_snapshot_ids
from groundscribe.observability.logging import Correlation, event_logger
from groundscribe.projects.content import Prepared
from groundscribe.projects.enums import RevisionKind
from groundscribe.projects.models import Project, Revision
from groundscribe.projects.revisions import RevisionLog
from groundscribe.sources.library import snapshot_ids
from groundscribe.sources.models import Source

MAX_TITLE_LENGTH = 200

#: How many rows one DELETE names, under every database's parameter limit.
_DELETE_BATCH = 500

_log = event_logger(__name__)


def clean_title(title: str) -> str:
    """A project title as it is stored: trimmed, and of a usable length."""
    cleaned = title.strip()
    if not cleaned or len(cleaned) > MAX_TITLE_LENGTH:
        raise InvalidInput(
            f"The title must be 1 to {MAX_TITLE_LENGTH} characters long.", field="title"
        )
    return cleaned


class ProjectLibrary:
    """Projects as their owners see them. Bound to a session; never commits."""

    def __init__(self, session: Session, log: RevisionLog, *, clock: Clock) -> None:
        self._session = session
        self._log = log
        self._clock = clock

    def create(self, owner: User, *, title: str | None, prepared: Prepared) -> Project:
        """A new project whose revision 1 is ``prepared``.

        Without a ``title`` the project takes the document's and keeps
        following it.
        """
        now = self._clock()
        project = Project(
            id=uuid.uuid4().hex,
            user_id=owner.id,
            title=prepared.title if title is None else clean_title(title),
            title_is_custom=title is not None,
            created_at=now,
            updated_at=now,
            document_etag=prepared.etag,
        )
        self._session.add(project)
        self._session.flush()
        self._log.append(
            project, prepared, kind=RevisionKind.CREATED, now=now, summary="Project created"
        )
        _log.info("project.created", _about(project))
        return project

    def owned_by(self, owner: User) -> list[tuple[Project, Revision, int]]:
        """The owner's projects, most recently edited first.

        Each comes with its head revision and the number of sources it holds.
        """
        sources = (
            select(func.count(Source.id))
            .where(Source.project_id == Project.id)
            .correlate(Project)
            .scalar_subquery()
        )
        rows = self._session.execute(
            select(Project, Revision, sources)
            .join(Revision, Revision.id == Project.head_revision_id)
            .where(Project.user_id == owner.id)
            .order_by(Project.updated_at.desc(), Project.id)
        )
        return [(project, head, count) for project, head, count in rows]

    def source_count(self, project: Project) -> int:
        """How many sources the project holds, whatever their role or state."""
        return self._session.execute(
            select(func.count(Source.id)).where(Source.project_id == project.id)
        ).scalar_one()

    def rename(self, project: Project, title: str) -> None:
        """Give the project a title of the person's own; it stops following the document."""
        project.title = clean_title(title)
        project.title_is_custom = True

    def delete(self, project: Project) -> None:
        """Remove the project, its revisions, its sources and the batches staged for it.

        The database removes the revisions and sources with the project (and
        their segments with them) and clears the project from jobs and
        operations that named it. The snapshot rows go too; the bytes are
        content-addressed, may be shared, and stay.
        """
        snapshots = [
            *self._session.scalars(
                select(Revision.snapshot_id).where(Revision.project_id == project.id)
            ),
            *snapshot_ids(self._session, Source.project_id == project.id),
            *staged_snapshot_ids(self._session, StagedImport.project_id == project.id),
        ]
        about = _about(project)
        self._session.delete(project)
        self._session.flush()
        for batch in batched(snapshots, _DELETE_BATCH):
            self._session.execute(delete(ArtifactSnapshot).where(ArtifactSnapshot.id.in_(batch)))
        _log.info("project.deleted", about)


def _about(project: Project) -> Correlation:
    return Correlation(user_id=project.user_id, project_id=project.id)


__all__ = ["MAX_TITLE_LENGTH", "ProjectLibrary", "clean_title"]
