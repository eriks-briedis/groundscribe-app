"""An article's line of revisions: read any of them, add to the end.

The line is never shortened or rewritten, with one exception that
:mod:`groundscribe.projects.saving` decides on: a young autosave at the head
takes the next autosave's document instead of being followed by it.
"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from groundscribe.accounts.errors import InvalidInput, NotFound
from groundscribe.document import Document, parse
from groundscribe.domain.enums import ArtifactType
from groundscribe.domain.models import ArtifactSnapshot
from groundscribe.projects.content import Prepared
from groundscribe.projects.enums import RevisionKind
from groundscribe.projects.locks import lock_article
from groundscribe.projects.models import Article, Project, Revision
from groundscribe.projects.titles import follow_oldest_article
from groundscribe.storage.blob_store import BlobStorage
from groundscribe.storage.snapshot_store import SnapshotStore

MAX_NAME_LENGTH = 80


class RevisionLog:
    """The revisions of articles. Bound to a session; never commits."""

    def __init__(self, session: Session, blobs: BlobStorage) -> None:
        self._session = session
        self._snapshots = SnapshotStore(session, blobs)

    def head(self, article: Article) -> Revision:
        """The article's current revision."""
        head = self._session.get(Revision, article.head_revision_id)
        assert head is not None, "an article always has a revision"
        return head

    def get(self, article: Article, ordinal: int) -> Revision:
        found = self._session.execute(
            select(Revision).where(Revision.article_id == article.id, Revision.ordinal == ordinal)
        ).scalar_one_or_none()
        if found is None:
            raise NotFound("No such revision.")
        return found

    def lock(self, article: Article) -> None:
        """Take the article's row lock (the project's first), and read its row again.

        Whoever changes the article's history takes it first, so two of them
        run one after the other and the second sees what the first wrote.
        SQLite needs no row lock: a writing transaction there already holds the
        database's.
        """
        lock_article(self._session, article)

    def name(self, article: Article, ordinal: int, name: str | None) -> Revision:
        """Give revision ``ordinal`` a name, or clear it with ``None``.

        Under the article's lock, so a save cannot replace the document of the
        revision while it is being named.
        """
        if name is not None:
            name = name.strip()
            if not name or len(name) > MAX_NAME_LENGTH:
                raise InvalidInput(
                    f"A version name must be 1 to {MAX_NAME_LENGTH} characters long.",
                    field="name",
                )
        self.lock(article)
        revision = self.get(article, ordinal)
        revision.name = name
        return revision

    def newest_first(self, article: Article) -> list[Revision]:
        return list(
            self._session.execute(
                select(Revision)
                .where(Revision.article_id == article.id)
                .order_by(Revision.ordinal.desc())
            ).scalars()
        )

    def content(self, revision: Revision) -> bytes:
        """The revision's document as stored."""
        snapshot = self._session.get(ArtifactSnapshot, revision.snapshot_id)
        assert snapshot is not None, "a revision always has a snapshot"
        return self._snapshots.read(snapshot)

    def document(self, revision: Revision) -> Document:
        return parse(self.content(revision))

    def append(
        self,
        article: Article,
        prepared: Prepared,
        *,
        kind: RevisionKind,
        now: datetime,
        summary: str | None = None,
        restored_from_ordinal: int | None = None,
    ) -> Revision:
        """Add a revision holding ``prepared`` and make it the article's head."""
        ordinal = self.head(article).ordinal + 1 if article.head_revision_id else 1
        revision = Revision(
            id=uuid.uuid4().hex,
            article_id=article.id,
            ordinal=ordinal,
            snapshot_id=self._write(prepared).id,
            kind=kind,
            summary=summary,
            word_count=prepared.word_count,
            created_at=now,
            updated_at=now,
            restored_from_ordinal=restored_from_ordinal,
        )
        self._session.add(revision)
        self._session.flush()
        article.head_revision_id = revision.id
        self._follow(article, prepared, now)
        return revision

    def replace_head_document(self, article: Article, prepared: Prepared, *, now: datetime) -> None:
        """Give the head revision a new document, keeping its place in the line."""
        head = self.head(article)
        superseded = head.snapshot_id
        head.snapshot_id = self._write(prepared).id
        head.word_count = prepared.word_count
        head.updated_at = now
        self._session.flush()
        # The row only: the bytes are content-addressed and may be shared.
        self._session.execute(delete(ArtifactSnapshot).where(ArtifactSnapshot.id == superseded))
        self._follow(article, prepared, now)

    def _follow(self, article: Article, prepared: Prepared, now: datetime) -> None:
        """Bring the article row in step with its new current document.

        The project's last change moves with it, which is what orders the user's projects, and
        its name with the article's title, when that is how the project is named.
        """
        article.document_etag = prepared.etag
        article.updated_at = now
        project = self._session.get_one(Project, article.project_id)
        project.updated_at = now
        if not article.title_is_custom and article.title != prepared.title:
            article.title = prepared.title
            follow_oldest_article(self._session, project)

    def _write(self, prepared: Prepared) -> ArtifactSnapshot:
        return self._snapshots.write(artifact_type=ArtifactType.DOCUMENT, content=prepared.content)


__all__ = ["MAX_NAME_LENGTH", "RevisionLog"]
