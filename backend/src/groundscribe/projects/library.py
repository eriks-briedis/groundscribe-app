"""A user's projects: create, list, rename, delete.

A project holds the sources its articles share, and the articles themselves
(:mod:`groundscribe.projects.articles`). Making a project makes its first article.
"""

from __future__ import annotations

import uuid
from itertools import batched
from typing import NamedTuple

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from groundscribe.accounts.context import Clock
from groundscribe.accounts.models import User
from groundscribe.db import lock_row
from groundscribe.domain.models import ArtifactSnapshot
from groundscribe.importing.models import StagedImport
from groundscribe.importing.staging import staged_snapshot_ids
from groundscribe.jobs.queue import JobQueue
from groundscribe.observability.logging import Correlation, event_logger
from groundscribe.projects.articles import ArticleLibrary
from groundscribe.projects.content import Prepared
from groundscribe.projects.models import Article, Project, Revision
from groundscribe.projects.revisions import RevisionLog
from groundscribe.projects.titles import clean_title
from groundscribe.sources.library import snapshot_ids
from groundscribe.sources.models import Source

#: How many rows one DELETE names, under every database's parameter limit.
_DELETE_BATCH = 500

_log = event_logger(__name__)


class ProjectRow(NamedTuple):
    """A project in the owner's list, with what is counted for it."""

    project: Project
    article_count: int
    source_count: int


class ProjectLibrary:
    """Projects as their owners see them. Bound to a session; never commits."""

    def __init__(self, session: Session, log: RevisionLog, *, clock: Clock) -> None:
        self._session = session
        self._articles = ArticleLibrary(session, log, clock=clock)
        self._clock = clock

    def create(
        self, owner: User, *, title: str | None, prepared: Prepared
    ) -> tuple[Project, Article]:
        """A new project with its first article, whose revision 1 is ``prepared``.

        Without a ``title`` the project is named for its article, whatever that is called
        while the project is not renamed: the document's first heading.
        """
        now = self._clock()
        project = Project(
            id=uuid.uuid4().hex,
            user_id=owner.id,
            title=prepared.title if title is None else clean_title(title),
            title_is_custom=title is not None,
            created_at=now,
            updated_at=now,
        )
        self._session.add(project)
        self._session.flush()
        article = self._articles.create(project, title=None, prepared=prepared)
        _log.info("project.created", _about(project))
        return project, article

    def owned_by(self, owner: User) -> list[ProjectRow]:
        """The owner's projects, most recently edited first.

        Each comes with the number of articles and of sources it holds.
        """
        articles = (
            select(func.count(Article.id))
            .where(Article.project_id == Project.id)
            .correlate(Project)
            .scalar_subquery()
        )
        sources = (
            select(func.count(Source.id))
            .where(Source.project_id == Project.id)
            .correlate(Project)
            .scalar_subquery()
        )
        rows = self._session.execute(
            select(Project, articles, sources)
            .where(Project.user_id == owner.id)
            .order_by(Project.updated_at.desc(), Project.id)
        )
        return [ProjectRow(project, articles, sources) for project, articles, sources in rows]

    def article_count(self, project: Project) -> int:
        """How many articles the project holds."""
        return self._session.execute(
            select(func.count(Article.id)).where(Article.project_id == project.id)
        ).scalar_one()

    def source_count(self, project: Project) -> int:
        """How many sources the project holds, whatever their role or state."""
        return self._session.execute(
            select(func.count(Source.id)).where(Source.project_id == project.id)
        ).scalar_one()

    def rename(self, project: Project, title: str) -> None:
        """Give the project a name of the person's own; it stops following its first article."""
        lock_row(self._session, project)
        project.title = clean_title(title)
        project.title_is_custom = True

    def delete(self, project: Project) -> None:
        """Remove the project, its articles, its sources and the batches staged for it.

        The database removes the articles with the project, and the revisions and
        everything else that hangs from them, and the sources (and their segments), and
        clears the project from jobs and operations that named it. The snapshot rows go
        too; the bytes are content-addressed, may be shared, and stay.

        What the project has waiting or running in the queue is cancelled first, under the
        project's lock, which whoever asks for work on one of its articles takes too: the
        jobs of its articles and the reading of its sources.
        """
        lock_row(self._session, project)
        JobQueue(self._session, clock=self._clock).cancel_for_project(project.id)
        snapshots = [
            *self._session.scalars(
                select(Revision.snapshot_id)
                .join(Article, Article.id == Revision.article_id)
                .where(Article.project_id == project.id)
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


__all__ = ["ProjectLibrary", "ProjectRow"]
