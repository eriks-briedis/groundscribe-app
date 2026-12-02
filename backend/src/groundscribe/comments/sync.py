"""Reconciling the comments of an article with its document, on every save and restore.

The document says which comments still have their text, by id. This module
makes the rows agree with it and nothing more: a comment whose mark is no longer
in the document is *detached*, and one whose mark is back is attached again,
exactly as claims are (:mod:`groundscribe.claims.sync`). It creates no comment (a
mark nobody wrote a row for is ignored), deletes none and never calls a model.
A detached comment keeps its text and its proposals, so undoing the removal
brings it back as it was. A note on the whole article has no mark to lose, so it
is never touched here.
"""

from __future__ import annotations

from datetime import datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from groundscribe.comments.enums import CommentScope
from groundscribe.comments.models import Comment
from groundscribe.document import Document, extract_pieces
from groundscribe.projects.models import Article


def reconcile(
    session: Session, article: Article, document: Document, revision_ordinal: int, now: datetime
) -> None:
    """Bring the article's comments in step with ``document``, its new current one.

    Runs in the save's transaction, under the article's lock. ``revision_ordinal``
    is part of what a save tells every reconciler and is not needed here.
    """
    marked = extract_pieces(document, "comment").keys()
    on_passages = select(Comment).where(
        Comment.article_id == article.id, Comment.scope == CommentScope.SELECTION
    )
    for comment in session.scalars(on_passages):
        is_marked = comment.id in marked
        if is_marked and comment.detached_at is not None:
            comment.detached_at = None
            comment.updated_at = now
        elif not is_marked and comment.detached_at is None:
            comment.detached_at = now
            comment.updated_at = now


__all__ = ["reconcile"]
