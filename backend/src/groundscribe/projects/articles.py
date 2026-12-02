"""The articles of a project: make, rename, duplicate, delete.

An article starts with a first revision, as a project's article always did: an empty page,
a document it is given, or the text of another article. Its sources are the project's, so
nothing here touches them.
"""

from __future__ import annotations

import uuid
from itertools import batched

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from groundscribe.accounts.context import Clock
from groundscribe.db import lock_row
from groundscribe.document import canonical_bytes, without_annotations
from groundscribe.domain.models import ArtifactSnapshot
from groundscribe.jobs.queue import JobQueue
from groundscribe.observability.logging import Correlation, event_logger
from groundscribe.projects.content import Prepared, measured
from groundscribe.projects.enums import RevisionKind
from groundscribe.projects.locks import lock_article
from groundscribe.projects.models import Article, Project, Revision
from groundscribe.projects.revisions import RevisionLog
from groundscribe.projects.titles import MAX_TITLE_LENGTH, clean_title, follow_oldest_article

#: How many rows one DELETE names, under every database's parameter limit.
_DELETE_BATCH = 500

#: What a copy's title ends with.
_COPY_SUFFIX = " (copy)"

_log = event_logger(__name__)


class ArticleLibrary:
    """The articles of a project as its owner sees them. Bound to a session; never commits."""

    def __init__(self, session: Session, log: RevisionLog, *, clock: Clock) -> None:
        self._session = session
        self._log = log
        self._clock = clock

    def create(
        self,
        project: Project,
        *,
        title: str | None,
        prepared: Prepared,
        summary: str = "Article created",
    ) -> Article:
        """A new article of the project whose revision 1 is ``prepared``.

        Without a ``title`` the article takes the document's and keeps following it.
        """
        lock_row(self._session, project)
        now = self._clock()
        article = Article(
            id=uuid.uuid4().hex,
            project_id=project.id,
            title=prepared.title if title is None else clean_title(title),
            title_is_custom=title is not None,
            created_at=now,
            updated_at=now,
            document_etag=prepared.etag,
        )
        self._session.add(article)
        self._session.flush()
        self._log.append(article, prepared, kind=RevisionKind.CREATED, now=now, summary=summary)
        follow_oldest_article(self._session, project)
        _log.info("article.created", _about(article))
        return article

    def rename(self, article: Article, title: str) -> None:
        """Give the article a title of the person's own; it stops following the document."""
        lock_article(self._session, article)
        article.title = clean_title(title)
        article.title_is_custom = True
        follow_oldest_article(self._session, self._session.get_one(Project, article.project_id))

    def duplicate(self, article: Article) -> Article:
        """A new article in the same project whose first revision is this one's current text.

        Its comments, claims, reviews and revisions are not copied, so the marks of claims
        and comments are taken off the text; a table keeps the source it was copied from.
        The title is the original's and ``(copy)``.
        """
        lock_article(self._session, article)
        document = without_annotations(self._log.document(self._log.head(article)))
        project = self._session.get_one(Project, article.project_id)
        copy = self.create(
            project,
            title=_copy_title(article.title),
            prepared=measured(document, canonical_bytes(document)),
            summary=f"Copied from {article.title}",
        )
        _log.info("article.duplicated", _about(copy), copied_from=article.id)
        return copy

    def delete(self, article: Article) -> None:
        """Remove the article with its revisions, claims, comments and reviews.

        Whatever the article has waiting or running in the queue is cancelled first, under the
        article's lock: whoever asks for work on it at the same moment is either before the
        deletion and has that work cancelled, or after it and finds no article. The database
        removes what hangs from the article and clears it from the jobs and operations that
        named it. The snapshot rows of its revisions go too; the bytes are content-addressed,
        may be shared, and stay.
        """
        lock_article(self._session, article)
        JobQueue(self._session, clock=self._clock).cancel_for_article(article.id)
        snapshots = list(
            self._session.scalars(
                select(Revision.snapshot_id).where(Revision.article_id == article.id)
            )
        )
        about = _about(article)
        project = self._session.get_one(Project, article.project_id)
        self._session.delete(article)
        self._session.flush()
        follow_oldest_article(self._session, project)
        for batch in batched(snapshots, _DELETE_BATCH):
            self._session.execute(delete(ArtifactSnapshot).where(ArtifactSnapshot.id.in_(batch)))
        _log.info("article.deleted", about)


def _copy_title(title: str) -> str:
    return f"{title[: MAX_TITLE_LENGTH - len(_COPY_SUFFIX)]}{_COPY_SUFFIX}"


def _about(article: Article) -> Correlation:
    return Correlation(project_id=article.project_id, article_id=article.id)


__all__ = ["ArticleLibrary"]
