"""Everything a revision reads, taken in one short transaction.

The model is called for as long as it takes, and no transaction is open
meanwhile, so the revision is written from this picture of the article, its notes
and its sources, and says which saved revision of the article it was taken at.
Whatever changed afterwards is the business of :mod:`groundscribe.revising.apply`.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from groundscribe.app.runtime import Runtime
from groundscribe.comments.enums import CommentScope, CommentStatus
from groundscribe.comments.models import Comment
from groundscribe.connections.targets import SavedConnection, read_connection
from groundscribe.document import Document
from groundscribe.projects.access import article_of_user
from groundscribe.projects.revisions import RevisionLog
from groundscribe.revising.request import RevisionRequest
from groundscribe.sources.enums import SourceRole
from groundscribe.sources.passages import Passage, ready_passages


@dataclass(frozen=True)
class NoteView:
    """A note as the run read it: a result is only recorded while it is still this."""

    id: str
    body: str


@dataclass(frozen=True)
class Snapshot:
    user_id: str
    project_id: str
    article_id: str
    #: The saved revision of the article that is read.
    revision_ordinal: int
    document: Document
    #: The notes of the request that are still waiting, oldest first.
    notes: tuple[NoteView, ...]
    #: The passages of the sources that are evidence.
    passages: tuple[Passage, ...]
    #: The saved connection as stored. The client is built from it when the snapshot is done
    #: with, so that no transaction is open while the endpoint's host name is resolved.
    connection: SavedConnection


def take_snapshot(
    session: Session,
    runtime: Runtime,
    *,
    user_id: str,
    article_id: str | None,
    request: RevisionRequest,
) -> Snapshot | None:
    """The article as the revision reads it, or ``None`` if it is gone or not the user's.

    Raises :class:`~groundscribe.connections.errors.NoModelConnection` if the
    user has no saved connection, and
    :class:`~groundscribe.connections.errors.KeyUnreadable` if its key cannot be read.
    Reads only, and builds no client: it is meant to run in a read transaction.
    """
    article = article_of_user(session, article_id, user_id)
    if article is None:
        return None
    revisions = RevisionLog(session, runtime.blobs)
    head = revisions.head(article)
    waiting = session.scalars(
        select(Comment)
        .where(
            Comment.article_id == article.id,
            Comment.id.in_(request.comment_ids),
            Comment.scope == CommentScope.ARTICLE,
            Comment.status == CommentStatus.PENDING,
        )
        .order_by(Comment.created_at, Comment.id)
    )
    return Snapshot(
        user_id=user_id,
        project_id=article.project_id,
        article_id=article.id,
        revision_ordinal=head.ordinal,
        document=revisions.document(head),
        notes=tuple(NoteView(note.id, note.body) for note in waiting),
        passages=ready_passages(session, article.project_id, None, SourceRole.SOURCE),
        connection=read_connection(session, runtime, user_id),
    )


__all__ = ["NoteView", "Snapshot", "take_snapshot"]
