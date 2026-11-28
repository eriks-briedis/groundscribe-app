"""A user's projects: create, list, rename, delete."""

from __future__ import annotations

import uuid
from itertools import batched

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from groundscribe.accounts.context import Clock
from groundscribe.accounts.errors import InvalidInput
from groundscribe.accounts.models import User
from groundscribe.domain.models import ArtifactSnapshot
from groundscribe.observability.logging import Correlation, event_logger
from groundscribe.projects.content import Prepared
from groundscribe.projects.enums import RevisionKind
from groundscribe.projects.models import Project, Revision
from groundscribe.projects.revisions import RevisionLog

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
            last_opened_at=now,
            document_etag=prepared.etag,
        )
        self._session.add(project)
        self._session.flush()
        self._log.append(
            project, prepared, kind=RevisionKind.CREATED, now=now, summary="Project created"
        )
        _log.info("project.created", _about(project))
        return project

    def owned_by(self, owner: User) -> list[tuple[Project, Revision]]:
        """The owner's projects with their head revisions, most recently edited first."""
        rows = self._session.execute(
            select(Project, Revision)
            .join(Revision, Revision.id == Project.head_revision_id)
            .where(Project.user_id == owner.id)
            .order_by(Project.updated_at.desc(), Project.id)
        )
        return [(project, head) for project, head in rows]

    def rename(self, project: Project, title: str) -> None:
        """Give the project a title of the person's own; it stops following the document."""
        project.title = clean_title(title)
        project.title_is_custom = True

    def mark_opened(self, project: Project) -> None:
        project.last_opened_at = self._clock()

    def delete(self, project: Project) -> None:
        """Remove the project and every revision of it.

        The database removes the revisions with the project and clears the
        project from jobs and operations that named it. The snapshot rows go
        too; the bytes are content-addressed, may be shared, and stay.
        """
        snapshot_ids = list(
            self._session.execute(
                select(Revision.snapshot_id).where(Revision.project_id == project.id)
            ).scalars()
        )
        about = _about(project)
        self._session.delete(project)
        self._session.flush()
        for batch in batched(snapshot_ids, _DELETE_BATCH):
            self._session.execute(delete(ArtifactSnapshot).where(ArtifactSnapshot.id.in_(batch)))
        _log.info("project.deleted", about)


def _about(project: Project) -> Correlation:
    return Correlation(user_id=project.user_id, project_id=project.id)


__all__ = ["MAX_TITLE_LENGTH", "ProjectLibrary", "clean_title"]
