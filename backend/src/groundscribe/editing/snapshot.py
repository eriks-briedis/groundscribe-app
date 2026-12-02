"""Everything a run reads, taken in one short transaction.

The model is called for as long as it takes, and no transaction is open
meanwhile, so the run works from this picture of the article, its comments and
its sources, and says which revision it was taken at. Whatever changed
afterwards is the business of :mod:`groundscribe.editing.apply`.
"""

from __future__ import annotations

from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from groundscribe.app.runtime import Runtime
from groundscribe.checking.snapshot import Snapshot as ArticleSnapshot
from groundscribe.checking.snapshot import take_snapshot as take_article_snapshot
from groundscribe.comments.enums import CommentStatus
from groundscribe.comments.models import Comment
from groundscribe.editing.request import EditRequest


@dataclass(frozen=True)
class CommentView:
    """A comment as the run read it: a result is only recorded while it is still this."""

    id: str
    body: str


@dataclass(frozen=True)
class Snapshot:
    #: The article at its head revision, its claims with the passages linked to them, the
    #: passages of the sources and the saved connection, as a check reads them.
    article: ArticleSnapshot
    #: The comments of the request that are still waiting for an edit, oldest first.
    comments: tuple[CommentView, ...]

    @property
    def user_id(self) -> str:
        return self.article.user_id

    @property
    def project_id(self) -> str:
        return self.article.project_id

    @property
    def article_id(self) -> str:
        return self.article.article_id


def take_snapshot(
    session: Session,
    runtime: Runtime,
    *,
    user_id: str,
    article_id: str | None,
    request: EditRequest,
) -> Snapshot | None:
    """The article as the run reads it, or ``None`` if it is gone or not the user's.

    Raises :class:`~groundscribe.connections.errors.NoModelConnection` if the
    user has no saved connection, and
    :class:`~groundscribe.connections.errors.KeyUnreadable` if its key cannot be read.
    Reads only, and builds no client: it is meant to run in a read transaction.
    """
    article = take_article_snapshot(session, runtime, user_id=user_id, article_id=article_id)
    if article is None:
        return None
    waiting = session.scalars(
        select(Comment)
        .where(
            Comment.article_id == article.article_id,
            Comment.id.in_(request.comment_ids),
            Comment.status == CommentStatus.PENDING,
            Comment.detached_at.is_(None),
        )
        .order_by(Comment.created_at, Comment.id)
    )
    return Snapshot(article, tuple(CommentView(comment.id, comment.body) for comment in waiting))


__all__ = ["CommentView", "Snapshot", "take_snapshot"]
